# One Image: The Fridge at 3 A.M.

[![make.fun · u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d)
[![rank](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d/prisma-ui/fridge-3am-poker/rank.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d)
[![reward](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d/prisma-ui/fridge-3am-poker/reward.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d)

An entry for the make.fun [One Image: The Fridge at 3 A.M.](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d) bounty.

`main.py` (Python 3, stdlib only) writes one 1024×1024 PNG to `/output/entry.png`: the fridge door has just opened at 3:00 and the bulb light catches the food mid-secret-poker-game, frozen and guilty. The milk carton is caught dealing, a card still in the air; the pickle palms an ace behind its back; the cheese sweats; the egg throws its arms up in surrender; the cake, one bite missing and a fork behind its back, whistles innocence with crumbs on its chin. One frame, no text — the joke is the caught stare.

The image is drawn by a small scanline rasterizer at 2× supersampling with a hand-written PNG encoder (zlib + struct), so it runs anywhere Python 3 does, with no dependencies and no network. Output is deterministic.

## Run

```sh
python3 main.py
# writes /output/entry.png
```
