# Arch Linux installer

## Usage:

```sh
# boot from Arch LiveCD;
#
# connnect to the internet, then install git:
pacman -Sy git

# clonse this repo
git clone https://github.com/iam28th/arch-installer
cd arch-installer


# copy config.example.config to config.toml,

# modify options & replace CHANGEME with actual values:
# selected disk, partition sizes, password hashes...
cp config.example.toml config.toml
vim config.toml

# (optionally) modify packages.toml to change what's installed
vim packages.toml

# run
./install.sh --full
reboot

# should boot as a configured user into a new system
```

This installer has been tested on a few devices of mine; see [Devices.md](Devices.md) for exact list.

## Limitations/TODOs
- no bios (only uefi)
- no swap partition
