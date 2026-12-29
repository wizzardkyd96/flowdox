# Details

To look things up. To get started, read the [README](../README.md).

## Results

| Result | What it is |
|---|---|
| `index.html` | the page with all diagrams, one file |
| `report.md` | what needs fixing, with file and line |
| `descriptions/` | the same descriptions as text files, for all project and library functions, with their links |

| Exit code | Meaning |
|---|---|
| 0 | nothing to fix |
| 1 | something to fix |
| 2 | could not run, or could not make the page. Without Graphviz, the report and `descriptions/` are still written |

## Settings file

Use one to fix the order, names and groups of the files: `flowdox settings.toml --out results`. All options are explained in [example/flowdox.toml](../example/flowdox.toml). Add `--only A1 A2` to draw only the files with these IDs in detail.

An optional `assumed.json` next to it holds descriptions for code that has none. The page marks them **[assumed]**:

```json
{"path/file.py": "What the file does.", "path/file.py::function": "What the function does."}
```

`--vendor drivers` names folders with code of others. Their functions are looked up, but not reviewed.

## Where descriptions and links come from

| | Description | Link |
|---|---|---|
| Python project | first line of the docstring ([PEP 257](https://peps.python.org/pep-0257/)) | the function on the page |
| C project | `@brief` or first paragraph of the comment above the function, else above its declaration in a header ([Doxygen](https://www.doxygen.nl/manual/docblocks.html)) | the function on the page |
| Python library | docstring of the installed library, asked in a separate Python process | function index `objects.inv` of its documentation ([intersphinx](https://www.sphinx-doc.org/en/master/usage/extensions/intersphinx.html)), in the installed version where it is online |
| C library | name line of the [Linux manual pages](https://man7.org/linux/man-pages/) | that page |

The address of a documentation site comes from the settings file, a short list in `library.py`, or the package itself ([Project-URL](https://packaging.python.org/en/latest/specifications/well-known-project-urls/)). A link is never guessed. A library without a function index gets a link to its start page, and the report says so. Downloads are kept in `~/.cache/flowdox`. Delete that folder to load them again.

## How C is read

C is read without compiling it. All variants of an `#if` are drawn as conditions. Calls through function pointers are not followed.

## Adding a language

A new language needs a reader like `py_reader.py` or `c_reader.py`. The drawing does not depend on the language.
