# Hokusai logo: 24x24 pixel wave in the style of Hokusai, with a red sun.
# Edit the grid, run this, then upscale to 1024 px (NEAREST) and run `npx tauri icon` in app/.
import sys
from PIL import Image
G="""
pppppppppppppppppppppppp
ppppppppppppppppprrrrppp
pppppppwwwwwpppprrrrrrpp
pppppwwbbbbbwwpprrrrrrpp
ppppwbbbbbbbbbwpprrrrppp
pppwbbllllbbbbbwpppppppp
ppwbbllkkkkbbbbbwppppppp
ppwbllkkpppkkbbbbwpppppp
pwbblkppppppkkbbbwpppppp
pwbblkpppppppkbbbwpppppp
pwbblkppppppkbbbbwpppppp
wbbblkppppwkbbbbwppppppp
wbbllkpppwbkbbbwpwpppppp
wbbllkppwpwbbwwpwppppppp
wbbbllkppppwwpwppppppppp
bbbbbllkppppwppppppppppp
bbbbbbllkkppppppppppppbb
kbbbbbbllbkkppppbbbbbbbb
kkbbbbbbbllbbkbbbbbbbbbb
kkkbbbbbbbbllbbbbbbkbbbb
kkkkbbbbbbbbbllbbbkkkbbb
kkkkkkbbbbbbbbbbbkkkkkkb
kkkkkkkkbbbbbbbkkkkkkkkk
kkkkkkkkkkkkkkkkkkkkkkkk
""".split()
PAL={"p":(239,230,210),"k":(27,42,82),"b":(47,92,150),"l":(120,165,205),"w":(251,248,240),"r":(214,72,60)}
assert len(G)==24 and all(len(r)==24 for r in G), [len(r) for r in G]
N=24; R=4.5
img=Image.new("RGBA",(N,N),(0,0,0,0))
for y,row in enumerate(G):
    for x,ch in enumerate(row):
        X,Y=x+.5,y+.5; cx,cy=min(max(X,R),N-R),min(max(Y,R),N-R)
        if (X-cx)**2+(Y-cy)**2<=R*R: img.putpixel((x,y),PAL[ch]+(255,))
img.save("logo24.png")  # 24x24; app icons: scale with NEAREST, then `npx tauri icon`
