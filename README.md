# Arch Linux installer

## Usage:

```sh
# boot from Arch LiveCD;
#
# connnect to the internet, then install git:
pacman -Sy git

# increase space at / (the installer needs ansible that is missing from livecd image)
mount -o remount,size=4G /run/archiso/cowspace

# clonse this repo
git clone https://github.com/iam28th/arch-installer
cd arch-installer

# optionally modify packages.toml to change what's installed
#
# copy config.example.config to config.toml,
# modify options & replace CHANGEME with actual values:
# selected disk, partition sizes, password hashes...
cp config.example.toml config.toml

# run

./instal.sh --full
reboot

# should boot as a configured user into a new system
```

## Limitations/TODOs
- no bios (only uefi)
- no swap partition
