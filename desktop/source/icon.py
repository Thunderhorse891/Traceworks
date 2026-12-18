"""Draw the same geometric owl used by the desktop button. Build-time only."""
from PIL import Image, ImageDraw
from pathlib import Path
base=Path(__file__).resolve().parents[1]
im=Image.new("RGBA",(256,256))
d=ImageDraw.Draw(im)
navy="#10263b"
mint="#5be1c4"
snow="#f4fffe"
d.rounded_rectangle((4,4,251,251),radius=66,fill=navy)
d.polygon([(41,48),(95,75),(161,75),(215,48),(207,124),(49,124)],fill=mint)
d.ellipse((43,70,213,220),fill=mint)
d.ellipse((39,74,131,166),fill=snow)
d.ellipse((125,74,217,166),fill=snow)
for x in [87,169]:
 d.ellipse((x-27,93,x+27,147),fill=navy)
 d.ellipse((x-1,101,x+14,116),fill=snow)
d.polygon([(108,154),(148,154),(128,184)],fill="#f5ac50")
im.save(base/"app"/"owl.ico",sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
im.resize((64,64),Image.Resampling.LANCZOS).save(base/"app"/"owl.png")
im.resize((32,32),Image.Resampling.LANCZOS).save(base/"app"/"small.png")
