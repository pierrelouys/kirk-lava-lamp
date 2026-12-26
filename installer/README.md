# XPD extractor
`make -j"$(nproc)"` (PSPDEV) gives an unencrypted `EBOOT.PBP`. It links without the C
library or zlib, which keeps it small.

Use it for any app: zip your files with paths from the Memory Stick root
(`PSP/GAME/MYAPP/...`), name it `data.zip`, and publish with:

    [Info]
    EID=gdp#
    Desc=My app
    Size=<both files, KB>
    Code=MYAPPINST
    AName=EBOOT.PBP
    FName=data.zip
    [File]
    A=http://host/EBOOT.PBP
    C=http://host/data.zip

The user runs "Installer" once. On success it deletes data.zip, itself and its folder.
Stored and deflated entries only; no ZIP64 or passwords. Add ICON0.PNG for an icon.

A rewrite after the idea in Sakya's P-SPot Extractor (itself based on Tipster's
UnzipUnrar). No code is copied from it.
