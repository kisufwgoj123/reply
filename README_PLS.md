# ghraphy


`ghraphy` is a small Python package for studying basic library design and
common Python tasks:

- arithmetic helpers

## Requirements

- Python 3.9 or newer


Install the package from the repository root:

```bash
python -m pip install --user .
```

To keep the inert `ghraphy.pth` file independently of the package, install it
separately after installing the package:

```bash
python manage_pth.py install
```

`pip uninstall ghraphy` will leave this separately managed file in user
`site-packages`. Remove it with `python manage_pth.py uninstall`.

## Public API

The package exports these helpers:

```python
import ghraphy

ghraphy.add(2, 3)
ghraphy.subtract(7, 4)

```

```python
import ghraphy

print(ghraphy.add(2, 3))       # 5
print(ghraphy.subtract(7, 4))  # 3
```

```bash
python -m unittest discover -s tests -v
```
