PyYAML 6.0.3, the pure Python source, unchanged. MIT licence; see LICENSE in this folder.
Origin: the package PyYAML 6.0.3 from PyPI (https://pypi.org/project/PyYAML/6.0.3/), the files of its folder `yaml`,
without the compiled extension `_yaml`.

It lies here so the bank's scripts run on a plain Python 3.9 or later with nothing installed: a script in
.system/scripts/ that says `import yaml` gets this folder. Do not edit the files. A newer PyYAML replaces the whole folder,
and the test suite must pass afterwards.
