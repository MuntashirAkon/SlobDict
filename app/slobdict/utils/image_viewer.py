# SPDX-License-Identifier: AGPL-3.0-or-later

from html import escape


def standalone_image_html(image_uri: str) -> str:
    """Build a fit-to-width image document with a click-to-zoom toggle."""
    image_uri = escape(image_uri, quote=True)
    return f"""<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1">
    <style>html,body{{margin:0;padding:0}} input{{position:absolute;opacity:0}} img{{display:block;max-width:100%;height:auto;cursor:zoom-in}} input:checked+label img{{max-width:none;cursor:zoom-out}}</style>
    </head><body><input type="checkbox" id="zoom"><label for="zoom"><img src="{image_uri}" alt=""></label></body></html>"""
