"""Restore PIL.ImageFont.getsize() removed in Pillow 10+.

pwnagotchi/cli.py imports this module; upstream Ragnar's installer generates it
(scripts/install_pwnagotchi.sh). Same code, shipped as a file here."""
from PIL import ImageFont

if not hasattr(ImageFont.FreeTypeFont, 'getsize'):
    def _getsize(self, text, *args, **kwargs):
        bbox = self.getbbox(text, *args, **kwargs)
        if bbox is None:
            return (0, 0)
        return (bbox[2] - bbox[0], bbox[3] - bbox[1])
    ImageFont.FreeTypeFont.getsize = _getsize

if not hasattr(ImageFont.FreeTypeFont, 'getmetrics'):
    def _getmetrics(self):
        bbox = self.getbbox('Ay')
        return bbox[3] if bbox else 0, 0
    ImageFont.FreeTypeFont.getmetrics = _getmetrics
