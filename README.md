# deluge-hybridhashfix

A Deluge 2 core plugin that keeps hybrid (BitTorrent v1 + v2) torrents under one
torrent ID for their whole lifetime, so Deluge keeps tracking them after their
metadata arrives.

## The problem

With libtorrent 2.x, Deluge identifies torrents through libtorrent's deprecated
`info_hash()` accessors. Those return the "best" hash, which is the v2 hash
truncated to 20 bytes as soon as the v2 hash is known. A hybrid torrent added
from a v1 magnet link (`xt=urn:btih:…`) only learns its v2 hash when its
metadata arrives. From then on, libtorrent reports a different ID from the one
Deluge registered. Deluge looks up the torrent for every libtorrent alert by
that ID, finds nothing, and drops the alert without logging anything.

Symptoms of an affected torrent:

- It stays in **Downloading** at 100% after the data is complete, and
  `is_finished` stays false. Sonarr and Radarr wait for `is_finished`, so they
  never import it.
- Its file list is empty and its size shows as 0 B. Meanwhile libtorrent
  reports it as seeding (`is_seed` is true).
- No `<torrent id>.torrent` is written to the `state` folder. After a restart
  the torrent comes back as a bare magnet and gets stuck again.
- `torrents.fastresume` is no longer written for any torrent, because Deluge
  waits for resume data from the stuck torrent that it never sees.
- A clean shutdown waits for the same resume data. It can hang until the
  process is killed, and the next start then reports
  "Bad shutdown detected".

v1-only torrents are not affected.

## How the fix works

The plugin replaces three libtorrent accessors in the Deluge daemon process:

- `torrent_handle.info_hash()`
- `torrent_info.info_hash()`
- `torrent_status.info_hash`

The replacements return the v1 hash whenever the torrent has one. v1-only
torrents get the same value as before. v2-only torrents keep libtorrent's
behaviour, the truncated v2 hash. Every place where Deluge derives a torrent ID
goes through one of these three accessors, so the ID stays stable without
changing Deluge itself.

The patch is applied when the plugin module is imported. Deluge enables plugins
before it loads its saved torrents, so the patch is in place for those torrents
too. Disabling the plugin restores libtorrent's accessors in the running
process.

## Requirements

- Deluge 2.2 running on libtorrent 2.x Python bindings.
- Tested with Deluge 2.2.0, libtorrent 2.0.14 and Python 3.14.

## Install

1. Copy the `HybridHashFix-0.1.egg` folder into the `plugins` folder of your
   Deluge config directory. That is `~/.config/deluge/plugins/` for a desktop
   install, and usually `/config/plugins/` in Docker images.
2. Enable **HybridHashFix**. Use Preferences → Plugins, or run:

   ```sh
   deluge-console "plugin --reload; plugin --enable HybridHashFix"
   ```

3. Restart the Deluge daemon if any torrent is already stuck. Enabling the
   plugin patches the running daemon straight away, but a stuck torrent has
   already missed its alerts. After the restart it fetches its metadata again,
   and Deluge tracks it normally.

## Constraints

- If a hybrid torrent was added from a `.torrent` file while the plugin was
  not running, Deluge saved it under its truncated v2 hash. With the plugin
  enabled, the same torrent gets its v1 hash. That no longer matches Deluge's
  saved state or the hash Sonarr and Radarr recorded. Removing the plugin has
  the same effect in reverse. Install or remove the plugin when no such
  torrents are in the session, or re-add them afterwards.
- The patch applies to the whole process, so other plugins in the daemon also
  see v1 hashes for hybrid torrents.

## Tests

The tests build v1-only, v2-only and hybrid torrents locally and transfer
metadata between two sessions on `127.0.0.1`, so they need no internet
access. Run them where Deluge and its libtorrent bindings are importable:

```sh
python3 -m unittest discover -s tests -v
```

## License

GPL-3.0-or-later. See [LICENSE](LICENSE). The plugin builds on Deluge's
plugin API, which is GPL-licensed.
