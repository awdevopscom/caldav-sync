#!/usr/bin/env python3
"""Run vdirsyncer with an iCloud-aware CalDAV storage.

Usage: run_vdirsyncer.py VDIRSYNCER_ARGS...   (for example: --config FILE sync)

Takes the same arguments as the vdirsyncer command. It adds one storage type,
"icloud_caldav", which render_config.py uses for the iCloud side. It is
vdirsyncer's own CalDAV storage, except that:

- events are rewritten with icloud_items.add_end() before they are written to
  iCloud, because iCloud refuses timed events with no end;
- events read from iCloud are passed through icloud_items.drop_added_end(), so
  the two sides still compare equal and the sync does not copy them back.

A config that uses "icloud_caldav" only works through this script, not with the
plain vdirsyncer command.
"""
from vdirsyncer.cli import app
from vdirsyncer.cli.utils import storage_names
from vdirsyncer.storage import dav
from vdirsyncer.vobject import Item

from icloud_items import add_end, drop_added_end

STORAGE_TYPE = "icloud_caldav"


class ICloudCalDAVStorage(dav.CalDAVStorage):
    storage_name = STORAGE_TYPE

    async def _put(self, href, item, etag):
        # upload() and update() both write through _put().
        return await super()._put(href, Item(add_end(item.raw)), etag)

    async def get_multi(self, hrefs):
        # get() reads through get_multi().
        async for href, item, etag in super().get_multi(hrefs):
            yield href, Item(drop_added_end(item.raw)), etag


# vdirsyncer's discovery hands its HTTP connection only to storage classes it
# knows by class name (cli/discover.py), so this class must carry the name of
# the class it extends. Without this, discovery fails with "icloud_caldav
# storage doesn't take the parameters: type".
ICloudCalDAVStorage.__name__ = "CalDAVStorage"


def register():
    # vdirsyncer looks storage types up in this table by the config's `type`.
    storage_names._storages[STORAGE_TYPE] = ICloudCalDAVStorage


if __name__ == "__main__":
    register()
    app()
