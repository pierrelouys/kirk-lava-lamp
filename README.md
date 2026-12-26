# KIRK Lava Lamp: site branch

    site/        the website; site/dl/EBOOT.PBP is the built installer
    installer/   installer source (make, then copy EBOOT.PBP to site/dl/)
    tools/       pack.py, run by the Action; art.py redraws sign.gif, mem.png, lava.swf;
                 shots.py crops the girl page pictures from screenshots
    .github/     builds and publishes on every push to `site`

## Publish (once)
1. Push this folder's contents as the `site` branch.
2. Settings, Pages, Source: **GitHub Actions**.
3. Settings, Environments, github-pages, Deployment branches: add `site`.
4. Actions, pages: re-run if the first run was refused.

## Pipeline
1. The Action downloads the release, moves its files under `PSP/GAME/KIRKLAVA/` as
   `data.zip`, writes `kirklava.xpd` with the real size and address, and publishes.
2. On the PSP (nftls plugin on), open the site and choose Install.
3. The XPD saves the installer and `data.zip` into `PSP/GAME/KIRKLAVAINST/`.
4. Run "Installer" from Game, Memory Stick. It unpacks the lamp and removes itself.
5. Run KIRK Lava Lamp.

Every publish packs the latest existing release. After releasing a new one, re-run the Action.

Pages: girl.htm, show.htm; lab.htm is an unlinked device test. NETFRONT_REFERENCE.md describes the browser; tools/netfront/ reads the firmware.
tv.htm is the Channel 1974 page, built by tools/tv.py (stir-the-wax: tools/swarm.py).
clip.htm plays clip.swf, built from captured frames by tools/clip.py FRAME_DIR.
tools/split_clip.py cuts clip.swf into s0.swf, s1.swf, ...; clip.htm plays clip_s.swf, which shows a loading screen for the first one and downloads each later one while the one before plays.
