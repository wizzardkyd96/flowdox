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
| 2 | could not run, or could not make the page |

## Settings file

Use one to fix the order, names and groups of the files: `flowdox settings.toml --out results`. All options are explained in [example/flowdox.toml](../example/flowdox.toml). Add `--only A1 A2` to draw only the files with these IDs in detail.

An optional `assumed.json` next to it holds descriptions for code that has none. The page marks them **[assumed]**:

```json
{"path/file.py": "What the file does.", "path/file.py::function": "What the function does."}
```

**Open the code from a drawing.** With the line `editor` in the settings file, a click on a box of a function opens its line in your editor. A box that already leads somewhere opens its code with Ctrl+click (Cmd+click on a Mac). The line numbers in the tables are links too.

| Opens in | Setting |
|---|---|
| VS Code ([its links](https://code.visualstudio.com/docs/configure/command-line#_opening-vs-code-with-urls)) | `editor = "vscode://file/{path}:{line}"` |
| GitHub ([its links](https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/creating-a-permanent-link-to-a-code-snippet)) | `editor = "https://github.com/<owner>/<repository>/blob/<commit>/{file}#L{line}"` |

For more than one program, give each a name. The first one opens with a click on a box, and all of them stand above every drawing:

```toml
editor = {"VS Code" = "vscode://file/{path}:{line}", "PyCharm" = "jetbrains://pycharm/navigate/reference?project=<project>&path={file}:{line}"}
```

The PyCharm link needs the JetBrains Toolbox. It is [described by users](https://intellij-support.jetbrains.com/hc/en-us/community/posts/4417664329618), not by JetBrains, and we have not tested it.

Above every drawing there are also, without any setting, a link that shows the script in the browser and a button that copies its path. A web page cannot start a program such as Notepad by itself, so paste the path into its **Open** window.

`{path}` is the full path on your computer, so the links to an editor work only there. `{file}` is the path inside the repository. Make the page again after you change the code, or the lines no longer fit.

`--vendor drivers` names folders with code of others. Their functions are looked up, but not reviewed.

## Which view a project starts with

flowdox goes through these questions from top to bottom. The first yes decides what **Full view** shows:

| Question | Full view |
|---|---|
| Does the settings file have the part `[dataflow]`? | **Steps and topics**: one row per step, one column per topic, for any number of files |
| Are there more than 40 boxes, in at least 2 folders, with more than 2 boxes per folder on average? | **Folders**: one box per folder. A click opens it, and **All files** shows every file |
| Neither? | **Files**: one box per file |

A box is one file. In C, a file and its header count as one. To see the second case, draw [example/hotel](../example/hotel): 17 files in 5 folders, with a limit of 10.

| Number | Why | Change it |
|---|---|---|
| 40 boxes | our choice, by eye: above that, the lines are hard to follow | `max_files = 60` in the settings file |
| 2 boxes per folder | with fewer, folders would not make the drawing simpler | `MIN_PER_FOLDER` in [`pipeline.py`](../flowdox/pipeline.py) |

**Steps and topics are never guessed.** Which files use each other is in the code, but not in which order the steps come. You need:

| What | Where | Without it |
|---|---|---|
| the folder of each step, in order | `rows` under `[dataflow]` in the settings file. **Required** | flowdox stops and says what is missing |
| each script, with its column | a `[[script]]` with `id`, `group` and `path` in the settings file | every file with functions is drawn, and its folder is its column |
| each script in the folder of its step | your project | it stands below the rows, as shared code |
| what each script reads | `Reads:` in the docstring at the top of the script | no arrow, and a line in the report |
| what each script saves | file name, at least two spaces, one sentence, in the same docstring | the green box shows only the file name, and a line in the report |

[example/fruits](../example/fruits) has all of it, in a project that is small enough to read in a few minutes. Its [settings file](../example/fruits/flowdox.toml) is made to be copied.

## The pipeline without steps and topics

| What you see | Rule |
|---|---|
| Rows | a file stands below everything it uses |
| Box with `.c + .h` | a C file and the header of the same name, the closest one when there are several |
| Line that goes up | a circle: the files or folders need each other. As few lines as possible go up ([Eades, Lin and Smyth, 1993](https://doi.org/10.1016/0020-0190(93)90079-O)) |
| Missing line | another file already leads there. The hover text of the box names it under **Also uses** |
| White box | nothing to open, for example a header without functions |

## The data flow view

With it, **Full view** shows the data flow, and the list **End script ...** shows only what leads to one script: its data, the scripts that make it, and the shared code all of them use. Without it, the same views are drawn from the imports, in the same style.

It needs a settings file with the part `[dataflow]`. The one of the fruits, [example/fruits/flowdox.toml](../example/fruits/flowdox.toml), has every option. [example/bakery](../example/bakery) is a second example.

| On the page | Where it is written |
|---|---|
| Row, with its number | a folder named in `rows`. A script belongs to the row its folder ends with |
| Hover text of a row | first line of the `__init__.py` in that folder, the place for it by [PEP 257](https://peps.python.org/pep-0257/). A text in the settings under `[dataflow.texts]` replaces it |
| Column | the `group` of the scripts, or their `column` when they should stand in another one. The order is the one of the texts |
| Hover text of a column or of the green box | in the settings under `[dataflow.texts]` |
| Green box on top | `source`, the name for the files everything starts from. A list such as `["till (csv)", "stock list"]` gives one box each. A part in brackets may be left out below `Reads:` |
| Arrow | the part `Reads:` of a docstring. Every script of the project that is named there gets an arrow, and a green box on top gets one when its name is there |
| Small green box | the files in `Reads:` that stand before `written by` and the name of a script. The box is drawn below that script. A saved file that no script reads is not shown |
| What a file is, on lines and green boxes | a line of the docstring with the name of the file, at least two spaces, and one sentence. For a saved file it stands in the script that saves it, for a file of the source below `Reads:` in the script that opens it |
| What is inside a file | lines `Name: a, b, c` below the line of the file, indented further. The name is free, for example `Signals:` or `Panels:` |
| Hover text of a script | its first line, and every file it describes with what is inside, without the ones below `Reads:` |
| Functions and constants on a line | the code: what the script at the end imports from the one at the start, and the functions it uses through other scripts. The sentence is the first line of the docstring of the function |
| Shared code at the bottom | scripts in no row, or with `helper = true`. With two or more groups, each has its title |

`Reads:` goes on for all lines below it that are indented further. In C, it stands in the `/* */` comment at the top of the file:

```python
"""Work out which share of the baked pieces was left over.

Reads: sold.json (written by count/count_sales.py)
       left.json (written by count/count_leftovers.py)
Saves: waste.json  how much was baked for nothing
           Stats: share left over per day (%), day with the most left over
"""
```

Only the scripts listed in the settings have a page. One that they use but that is not listed is in the report, and its hover text says **no page**.

A label without a text says **[missing]** when the mouse is on it. The report lists it, and also a file without a description, a script that does not say what it reads, a name that is not in the project, and an arrow that would go back up.

An arrow is only as right as its docstring. `--check` looks for a trace of each one in the code: a file name both scripts use, or a function one takes from the other, directly or through one other script. It also looks for the name of each saved file in the script that should write it, and lists scripts of one column that use the same file name without an arrow. A name that is put together from variables can not be found. The report also notes what a script takes from the code of another step without an arrow, such as a single constant. What has no trace is listed as "look yourself".

The lines are placed on a grid, each on its cheapest free way ([Lee, 1961](https://doi.org/10.1109/TEC.1961.5219222), with [A*](https://doi.org/10.1109/TSSC.1968.300136)). Two lines may cross, but never lie on each other.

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
