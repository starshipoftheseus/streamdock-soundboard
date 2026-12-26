# Other people's work

Stream Dock Soundboard is under the [MIT licence](LICENSE). The portable version (the zip with the exe) comes with the
work of others below, each part under its own licence. The setup version and the source code don't include any of it:
`setup.cmd` downloads the packages from [PyPI](https://pypi.org).

The licences here are the ones the packages state about themselves. Their full texts, also for the libraries inside them
(OpenBLAS in numpy, for example, or FreeType in Pillow), are in `python\packages\<package>.dist-info`, or
`.venv\Lib\site-packages` in the setup version.

## Python

The folder `python\` holds [Python](https://www.python.org) for Windows from the Python Software Foundation, unchanged except
that parts nobody needs here were left out. Its licence, and those of what it comes with (such as OpenSSL, SQLite and
Microsoft's runtime files), are in `python\LICENSE.txt`.

## Packages it asks for

| Package | Version | Licence |
|---|---|---|
| pyatv | 0.18.0 | MIT |
| srptools | 1.0.1 | BSD-3-Clause |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT |
| miniaudio (pyminiaudio) | 1.73 | MIT |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| Pillow | 13.0.0 | MIT-CMU |

## Packages those bring along

Their versions are in [constraints.txt](constraints.txt).

| Package | Licence |
|---|---|
| aiohappyeyeballs | PSF-2.0 |
| aiosignal | Apache-2.0 |
| annotated-types | MIT |
| attrs | MIT |
| certifi | MPL-2.0 |
| cffi | MIT-0 |
| chacha20poly1305-reuseable | Apache-2.0 OR BSD-3-Clause |
| charset-normalizer | MIT |
| cryptography | Apache-2.0 OR BSD-3-Clause |
| frozenlist | Apache-2.0 |
| idna | BSD-3-Clause |
| ifaddr | MIT |
| multidict | Apache-2.0 |
| propcache | Apache-2.0 |
| protobuf | BSD-3-Clause |
| pycparser | BSD-3-Clause |
| pydantic | MIT |
| pydantic_core | MIT |
| requests | Apache-2.0 |
| six | MIT |
| tabulate | MIT |
| tinytag | MIT |
| typing-inspection | MIT |
| typing_extensions | PSF-2.0 |
| urllib3 | MIT |
| yarl | Apache-2.0 |
| zeroconf | LGPL-2.1-or-later |

zeroconf (LGPL) and certifi (MPL) are included unchanged, only without their tests. Their source code is next to the compiled
files in `python\packages`, and at [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf) and
[python-certifi](https://github.com/certifi/python-certifi). You may change or replace them: exchange the files in that
folder.

For developers only (`requirements-dev.txt`): pytest (MIT), colorama (BSD), iniconfig (MIT), packaging
(Apache-2.0 OR BSD-2-Clause), pluggy (MIT), Pygments (BSD-2-Clause).

## The USB protocol

How to talk to the Stream Dock was learnt from public open-source projects:
[mirajazz](https://github.com/4ndv/mirajazz), [opendeck-akp153](https://github.com/4ndv/opendeck-akp153) and
MiraBox's own MIT-licensed [StreamDock Device SDK](https://github.com/MiraboxSpace/StreamDock-Device-SDK).
No code was copied from them.

## Sounds and icons

The sounds in `sounds/demo/` and the pictures in `icons/` are made by the scripts in `tools/`, from nothing.
They are public domain ([CC0](https://creativecommons.org/publicdomain/zero/1.0/)).

## Names

Mirabox and Stream Dock are names of MiraBox. HomePod and AirPlay are names of Apple. Elgato and Stream Deck are
names of their owners. This project is not made by, or connected to, any of them.
