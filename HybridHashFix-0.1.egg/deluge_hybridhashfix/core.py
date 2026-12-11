"""Keep hybrid (v1+v2) torrent IDs stable in Deluge.

Deluge keys every torrent by ``str(handle.info_hash())`` and resolves each
libtorrent alert the same way. In libtorrent 2.x the deprecated ``info_hash``
accessors return ``info_hashes().get_best()``, which is the truncated v2 hash
as soon as the v2 hash is known. A hybrid torrent added from a v1 magnet link
learns its v2 hash only when its metadata arrives, so its ID would change
mid-session and Deluge would ignore every later alert for it: the file list,
the finished state and its resume data would never be recorded.

This plugin makes those accessors return the v1 hash whenever the torrent has
one. v1-only torrents are unaffected and v2-only torrents keep libtorrent's
behaviour. The patch is process-wide and is installed on import, so it is
active before Deluge loads its saved torrents.
"""

import logging

from deluge._libtorrent import lt
from deluge.plugins.pluginbase import CorePluginBase

log = logging.getLogger(__name__)

_originals = {}


def _handle_info_hash(handle):
    hashes = handle.info_hashes()
    if hashes.has_v1():
        return hashes.v1
    return _originals['torrent_handle'](handle)


def _torrent_info_info_hash(torrent_info):
    hashes = torrent_info.info_hashes()
    if hashes.has_v1():
        return hashes.v1
    return _originals['torrent_info'](torrent_info)


def _torrent_status_info_hash(status):
    hashes = status.info_hashes
    if hashes.has_v1():
        return hashes.v1
    return _originals['torrent_status'].__get__(status, type(status))


def install():
    if _originals:
        return
    _originals['torrent_handle'] = lt.torrent_handle.info_hash
    _originals['torrent_info'] = lt.torrent_info.info_hash
    _originals['torrent_status'] = lt.torrent_status.__dict__['info_hash']
    lt.torrent_handle.info_hash = _handle_info_hash
    lt.torrent_info.info_hash = _torrent_info_info_hash
    lt.torrent_status.info_hash = property(_torrent_status_info_hash)
    log.info('libtorrent info_hash accessors now prefer the v1 hash')


def uninstall():
    if not _originals:
        return
    lt.torrent_handle.info_hash = _originals.pop('torrent_handle')
    lt.torrent_info.info_hash = _originals.pop('torrent_info')
    lt.torrent_status.info_hash = _originals.pop('torrent_status')
    log.info('libtorrent info_hash accessors restored')


install()


class Core(CorePluginBase):
    def enable(self):
        install()

    def disable(self):
        uninstall()

    def update(self):
        pass
