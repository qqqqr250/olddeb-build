# OldDeb apt repository

This package adds

```
deb [trusted=yes] https://qqqqr250.github.io/olddeb/repo ./
```

to `/etc/apt/sources.list.d/olddeb.list`. After installing it:

```sh
sudo apt update
sudo apt install olddeb-base olddeb-desktop olddeb-browser
```

or, in one step, `sudo olddeb-enable-repo --install`.

From then on, OldDeb components update in place:

```sh
sudo apt update && sudo apt upgrade
```

The repository is unsigned, so apt is told to trust it (`trusted=yes`).
Packages are served over HTTPS from GitHub Pages. The amd64 `olddeb-browser`
package downloads the pinned Helium tarball during installation; the tarball
is not stored in the repository.
