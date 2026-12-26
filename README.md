# KIRK Lava Lamp: site branch

    site/        the website; site/dl/EBOOT.PBP is the built installer
    installer/   installer source (make, then copy EBOOT.PBP to site/dl/)
    tools/       pack.py, run by the Action; art.py redraws sign.gif, mem.png, lava.swf; bench.py makes the benchmark (open bench.htm)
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
