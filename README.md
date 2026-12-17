# Arch Linux installer

## Usage:

```sh
# boot from Arch LiveCD;
#
# optionally modify packages.toml to change what's installed
#
# copy config.example.config to config.toml,
# modify options & replace CHANGEME with actual values:
# selected disk, partition sizes, password hashes...
cp config.example.toml config.toml

# run
./instal.sh
reboot

# should boot as a configured user into a new system
```

## Limitations/TODOs
- no bios (only uefi)
- no swap partition
