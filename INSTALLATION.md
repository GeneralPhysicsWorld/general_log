# Installation

The Python package and the C++ header install separately. Take one or both.

Every command names a tag. The tags are listed at [github.com/GeneralPhysicsWorld/general_log/tags](https://github.com/GeneralPhysicsWorld/general_log/tags). A tag gives the same code on every computer, and a project changes the version only when it changes the tag.

| Need | Section |
| --- | --- |
| try it in an environment | [pip](#pip) |
| a Python project that uses it | [Project dependency](#project-dependency) |
| a conda environment | [conda](#conda) |
| a C++ project | [C++](#c) |
| replace a submodule | [From a submodule](#from-a-submodule) |
| change the library itself | [Development](#development) |

## Python

Python 3.10 or newer.

### pip

```bash
pip install "general-log @ git+https://github.com/GeneralPhysicsWorld/general_log.git@v2.1.1"
```

With extras:

```bash
pip install "general-log[progress,run] @ git+https://github.com/GeneralPhysicsWorld/general_log.git@v2.1.1"
```

| Extra | Adds |
| --- | --- |
| `progress` | tqdm progress bars |
| `notebook` | tqdm and ipywidgets, for progress bars in Jupyter |
| `color` | colorama on Windows |
| `run` | NumPy and h5py, for the run folders of `general_log.run` |

### Project dependency

In `pyproject.toml`:

```toml
[project]
dependencies = [
    "general-log @ git+https://github.com/GeneralPhysicsWorld/general_log.git@v2.1.1",
]
```

The quoted line also works in `requirements.txt`, without the quotes.

### conda

The package is not on a conda channel. Conda installs it through pip, from `environment.yml`:

```yaml
name: my-project
channels: [conda-forge]
dependencies:
  - python=3.12
  - pip
  - pip:
      - "general-log @ git+https://github.com/GeneralPhysicsWorld/general_log.git@v2.1.1"
```

```bash
conda env create -f environment.yml
```

### Check

```bash
python -c "from general_log import get_global_logger; get_global_logger().info('ready')"
```

## C++

A C++20 compiler and CMake 3.23 or newer. The target is `general_log::general_log` in both cases.

### In the build of a project

CMake downloads the header at configure time. No install is needed.

```cmake
include(FetchContent)
FetchContent_Declare(general_log
    GIT_REPOSITORY https://github.com/GeneralPhysicsWorld/general_log.git
    GIT_TAG        v2.1.1)
FetchContent_MakeAvailable(general_log)

target_link_libraries(app PRIVATE general_log::general_log)
```

Configure on a computer with internet access. The compute nodes of a cluster often have none.

### Once per computer

```bash
git clone --depth 1 --branch v2.1.1 https://github.com/GeneralPhysicsWorld/general_log.git
cmake -S general_log -B general_log/build
cmake --build general_log/build
cmake --install general_log/build --prefix ~/.local
```

```cmake
find_package(general_log 2.1 REQUIRED)
target_link_libraries(app PRIVATE general_log::general_log)
```

If CMake does not find it, add `-DCMAKE_PREFIX_PATH=$HOME/.local`.

## Update

Change the tag in the dependency line and install again. With CMake, change `GIT_TAG` and configure again.

## From a submodule

Run these commands in the root of the project. Adjust the folder when the submodule lies elsewhere. The first one prints local changes, which the others would delete.

```bash
git -C deps/general_log status --short
git submodule deinit -f deps/general_log
git rm -f deps/general_log
rm -rf .git/modules/deps/general_log
```

Then add the [project dependency](#project-dependency) or the [CMake lines](#in-the-build-of-a-project), and remove every `sys.path` or include path that led to the submodule. The import `general_log` stays the same.

## Development

```bash
git clone https://github.com/GeneralPhysicsWorld/general_log.git
cd general_log
pip install -e ".[dev,run]"
pytest
```

To try a local copy in another project, run `pip install -e ../general_log` in the environment of that project. With CMake, add `-DFETCHCONTENT_SOURCE_DIR_GENERAL_LOG=../general_log`.
