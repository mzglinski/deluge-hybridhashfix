"""Tests for deluge_hybridhashfix.core.

The tests build v1-only, v2-only and hybrid torrents locally and move metadata
between two sessions on 127.0.0.1, so they need no internet access. Run them
where Deluge and its libtorrent bindings are importable:

    python3 -m unittest discover -s tests -v
"""

import os
import sys
import tempfile
import time
import unittest

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'HybridHashFix-0.1.egg')
)

from deluge._libtorrent import lt  # noqa: E402

from deluge_hybridhashfix import core  # noqa: E402

PAYLOAD_SIZE = 3 * 256 * 1024


def setUpModule():
    # Importing the module installs the patch; each test decides when it applies.
    core.uninstall()


def make_torrent(directory, flags=0):
    path = os.path.join(directory, 'payload.bin')
    with open(path, 'wb') as f:
        f.write(os.urandom(PAYLOAD_SIZE))
    fs = lt.file_storage()
    lt.add_files(fs, path)
    ct = lt.create_torrent(fs, 0, flags)
    lt.set_piece_hashes(ct, directory)
    return lt.torrent_info(ct.generate())


def local_session():
    return lt.session(
        {
            'listen_interfaces': '127.0.0.1:0',
            'enable_dht': False,
            'enable_lsd': False,
            'enable_upnp': False,
            'enable_natpmp': False,
            'alert_mask': 0,
        }
    )


def wait_for(predicate, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.1)
    return False


def truncated_v2(hashes):
    return str(hashes.v2)[:40]


class TorrentInfoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        core.uninstall()
        self.tmp.cleanup()

    def test_hybrid_reports_v1(self):
        ti = make_torrent(self.tmp.name)
        hashes = ti.info_hashes()
        self.assertTrue(hashes.has_v1() and hashes.has_v2())
        self.assertEqual(str(ti.info_hash()), truncated_v2(hashes))

        core.install()
        self.assertEqual(str(ti.info_hash()), str(hashes.v1))

    def test_v1_only_unchanged(self):
        ti = make_torrent(self.tmp.name, lt.create_torrent.v1_only)
        before = str(ti.info_hash())

        core.install()
        self.assertEqual(str(ti.info_hash()), before)
        self.assertEqual(before, str(ti.info_hashes().v1))

    def test_v2_only_unchanged(self):
        ti = make_torrent(self.tmp.name, lt.create_torrent.v2_only)
        before = str(ti.info_hash())

        core.install()
        self.assertEqual(str(ti.info_hash()), before)
        self.assertEqual(before, truncated_v2(ti.info_hashes()))


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.seed_dir = os.path.join(self.tmp.name, 'seed')
        self.leech_dir = os.path.join(self.tmp.name, 'leech')
        os.makedirs(self.seed_dir)
        os.makedirs(self.leech_dir)
        self.sessions = []

    def tearDown(self):
        core.uninstall()
        del self.sessions
        self.tmp.cleanup()

    def add(self, session, params):
        params.flags &= ~(lt.torrent_flags.paused | lt.torrent_flags.auto_managed)
        return session.add_torrent(params)

    def test_handle_and_status_report_v1_for_hybrid(self):
        ti = make_torrent(self.seed_dir)
        session = local_session()
        self.sessions.append(session)
        params = lt.add_torrent_params()
        params.ti = ti
        params.save_path = self.seed_dir
        handle = self.add(session, params)
        v1 = str(ti.info_hashes().v1)
        v2 = truncated_v2(ti.info_hashes())

        self.assertEqual(str(handle.info_hash()), v2)
        self.assertEqual(str(handle.status().info_hash), v2)

        core.install()
        self.assertEqual(str(handle.info_hash()), v1)
        self.assertEqual(str(handle.status().info_hash), v1)
        self.assertEqual(str(handle.torrent_file().info_hash()), v1)

    def test_v1_magnet_keeps_its_id_after_metadata(self):
        ti = make_torrent(self.seed_dir)
        v1 = str(ti.info_hashes().v1)
        v2 = truncated_v2(ti.info_hashes())

        seeder = local_session()
        leecher = local_session()
        self.sessions += [seeder, leecher]

        seed_params = lt.add_torrent_params()
        seed_params.ti = ti
        seed_params.save_path = self.seed_dir
        seed_params.flags |= lt.torrent_flags.seed_mode
        self.add(seeder, seed_params)

        magnet = lt.parse_magnet_uri('magnet:?xt=urn:btih:' + v1)
        magnet.save_path = self.leech_dir
        magnet.flags |= lt.torrent_flags.upload_mode
        core.install()
        handle = self.add(leecher, magnet)
        self.assertEqual(str(handle.info_hash()), v1)

        handle.connect_peer(('127.0.0.1', seeder.listen_port()))
        self.assertTrue(
            wait_for(lambda: handle.status().has_metadata),
            'metadata was not received from the local seeder',
        )
        self.assertTrue(handle.info_hashes().has_v2())
        self.assertEqual(str(handle.info_hash()), v1)
        self.assertEqual(str(handle.status().info_hash), v1)

        core.uninstall()
        self.assertEqual(str(handle.info_hash()), v2)


if __name__ == '__main__':
    unittest.main()
