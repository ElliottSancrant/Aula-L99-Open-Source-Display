# Distribution contents

The [MIT license](../LICENSE) covers the original L99 Studio code. The Windows editor and the optional Codex feed helper also carry their dependencies' license files.

| Dependency | Where it is used |
| --- | --- |
| [CPython](https://www.python.org/) | Embedded Windows runtime. The distributions include the Python license. |
| [Pillow](https://python-pillow.org/) | The desktop compiler renders page artwork with Pillow. The Windows ZIP includes its license and wheel metadata. |
| [pySerial](https://pyserial.readthedocs.io/) | The desktop companion talks to the wired display through pySerial. The Windows ZIP includes its license. |
| [h11](https://github.com/python-hyper/h11) and [wsproto](https://github.com/python-hyper/wsproto) | The feed helper bundles the two pinned wheels from `studio/packaging/third_party` and copies their licenses into its ZIP. |
| [esbuild](https://github.com/evanw/esbuild) | Build-time tool for the browser bundle. |

The AULA factory resources and updater come from the keyboard owner's original archive when building an install kit. The USB capture used in the [protocol notes](DISPLAY-PROTOCOL.md) is linked at its source.
