# flowdox

**See what a code base does, without reading every line.** Turns a Python or C repository into flowcharts you can click through.

![Two minutes with flowdox. A script with two functions, one has a description and one has none. One command draws it, lists the missing description and checks the drawing. The mouse is put on "feels_like": no description. On "statistics.mean": "Return the sample arithmetic mean of data", and a click opens the Python documentation. Then a description, a condition and a new file are typed, the command runs again, and the drawing shows all three. The second part sorts a bigger project: a settings file names the steps load, features, train, evaluate and plot, and a topic for each script. The page then has one row per step and one column per topic. The mouse shows what a saved file holds and the value of a constant, and a button opens the script](images/demo.gif)

*Draw a script, change it, draw it again. Then sort a bigger project into steps and topics. [Watch it as video, 2 min](images/demo.mp4), or run it yourself: the first part is `python example/demo.py`, the second is [the example with the fruits](#see-which-script-reads-the-results-of-which).*

flowdox reads your code and writes one web page with diagrams, plus a list of what is not documented. It never runs your code. No AI is involved: every box and arrow comes from the code itself, so the same code always gives the same page.

The visual style is inspired by [code2flow](https://github.com/scottrogowski/code2flow) by Scott Rogowski, due to its readable diagrams of which function calls which. flowdox extends this style to the steps inside a function, drawn from top to bottom on pages of a fixed size. It is written from scratch and contains no code from code2flow.

## Why you would want it

A colleague hands you 30 scripts. Or an AI wrote half of your project, it works, and now you have to say that it is correct. You open the first file, it imports three others, and ten minutes later you no longer know where you started.

Here you start at the result, for example the script that makes a figure. You see only the files that lead to it. You click one and see its functions, click a function and see its steps. If a condition is the wrong way round or a step is missing, you can see it in the drawing.

It helps when you want to:

- **review code** that a colleague, a student or an AI wrote, one function at a time
- **get into a project** you did not write, or wrote two years ago
- **find what nobody described**, with file and line
- **explain a method** to someone who does not program

## How it works

Think of a map: country, city, street. You always know which level you are on, and a click takes you closer.

| Level | You see | It answers |
|---|---|---|
| **Pipeline** | all files, and which one uses which | What is needed to get this result? |
| **File** | its functions, and which one calls which | What are the parts? |
| **Function** | every step, condition and loop, from top to bottom | What exactly happens? |

This is the first level, drawn for flowdox itself. The file you start is at the bottom, everything it needs is above it:

![The files of flowdox as boxes with right-angled arrows from top to bottom, from "source.py" at the top to "__main__.py" at the bottom. A dot marks where a line splits](images/pipeline.png)

A **dot** means that a line splits. Lines that cross without a dot are not connected. Put the mouse on a line to see what it carries.

In the other two levels, text never shrinks. When a drawing does not fit on an A4 sheet, it continues on the next one, and a black box with the sheet number takes you there.

## Install, once

You need [Python](https://www.python.org/downloads/) 3.12 or newer and [git](https://git-scm.com/downloads).

```
git clone https://github.com/wizzardkyd96/flowdox
cd flowdox
pip install -e ".[check]"
```

**On a Mac**, install the two programs from the links above first. The Python that comes with macOS is too old, so check that `python3 --version` says 3.12 or newer. **On Ubuntu**, install them with:

```
sudo apt install python3-venv git build-essential
```

Then, **on both**, use these lines instead. They also make a virtual environment (`.venv`), because the system [may not let `pip` install into its own Python](https://packaging.python.org/en/latest/specifications/externally-managed-environments/):

```
git clone https://github.com/wizzardkyd96/flowdox
cd flowdox
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[check]"
```

In a new terminal, run `source .venv/bin/activate` in the folder `flowdox` again before you use it.

## Your first run

The repository contains a tiny shop with two files. Draw it:

```
flowdox example/flowdox.toml --out results
```

**You should see** this among the lines in the terminal:

```
FIX No one-line description: 1  (add a docstring or a comment above the function, first line = one sentence)
      example/shop/receipt.py:10  forgotten
```

That is normal. The function `forgotten` has no description on purpose, so that you see what the report looks like.

Now open `results/index.html` in your browser and click **total** on the left. **You should see** this:

![The page of a small example. The function "total" is drawn from top to bottom: a loop over the items, a condition inside it, a call to the function "price", then a choice between two calculations. The mouse is on "math.floor" and a box explains it: "Return the floor of x as an Integral"](images/function.png)

Put the mouse on `math.floor`, then click the blue box with `price`. You are now inside `price`.

That is the whole idea: **hover to learn what something does, click to go inside.**

### See what happens when you change something

```
python example/demo.py
```

It draws a tiny script, opens the page, and waits. When you press Enter, it adds a description, a condition and a second file to the script and draws it again, like in the video at the top. After that, the script is yours to change.

## What you can do with it

### Look at your own project

```
flowdox path/to/your/repo --out path/to/results
```

Nothing is written into your project unless `--out` points there. For a large project, name the folders you care about:

```
flowdox path/to/your/repo --folders src app --out path/to/results
```

The folder has to be in a git repository, because flowdox asks git which files belong to the project. A copy on your computer is enough. You need no GitHub account and no commit, and files in `.gitignore` are left out.

| Your code is | What to do |
|---|---|
| a whole repository | give its main folder |
| a subfolder of a larger repository | give the subfolder: `flowdox path/to/your/repo/tools`. Only its files are drawn in detail. Files outside of it that they use appear as boxes |
| a [submodule](https://git-scm.com/book/en/v2/Git-Tools-Submodules), a repository inside another one | give the folder of the submodule: `flowdox path/to/your/repo/submodule`. It is drawn on its own. If the folder is empty, run `git submodule update --init` in the outer repository first |
| a repository that contains submodules | give its main folder. The submodules are **not** drawn with it, so run flowdox once for each. The report lists Python imports from them as "not installed" |
| not in git yet | run `git init` in its folder once |

### Follow one result back to its source

Open the list **End script ...** at the top left. It holds the files that no other file needs, usually the ones you start yourself. Pick one, and everything that does not lead to it disappears.

### Find your way in a large project

A drawing with a hundred files is hard to follow. With more than 40 files, **Full view** therefore starts with one box per folder. The repository has a small hotel to try it. Its [settings file](example/hotel/flowdox.toml) lowers the limit to 10, so its 17 files are already too many:

```
flowdox example/hotel/flowdox.toml --out results
```

Open `results/index.html`. **You should see** this first:

![The hotel as five boxes, one per folder: rooms, bookings, kitchen, bills and the main folder. Each box says how many files are in it. Arrows show which folder uses which](images/folders.png)

Click a folder to open it: its files are in the middle, the folders it uses are above, the folders that use it are below. **All files** on the left still shows everything at once. [The exact rule, and how to change the number](docs/details.md#which-view-a-project-starts-with).

In C, a file and its header are one box, such as `kettle.c + .h`. A line that goes up shows that files need each other in a circle, so there is no clear first one.

### See which script reads the results of which

Many projects work in steps: load the data, extract features, train a model, evaluate it, plot the results. The scripts are then connected by the files they save, and that is not visible in the imports. With a small settings file, **Full view** shows the results instead of the imports. The repository has an example that learns to tell apples, lemons and pears apart:

```
flowdox example/fruits/flowdox.toml --out results
```

Open `results/index.html`. **You should see** this first:

![The data flow of the fruits. Five rows, load, features, train, evaluate and plot. Four columns, Fruits, Average, Neighbours and Comparison. A green box with the raw data is on top. Small green boxes below the scripts name the files they save, such as the two trained models. Arrows lead down from script to script, and dots mark where a line splits](images/dataflow.png)

- **A row is a step, a column is a topic.** Read down a column to follow one topic. Put the mouse on a label to learn more about it.
- **A small green box** is a file that one script saves and the next ones read, here the features, the two trained models and the scores. Put the mouse on it to see what the data is. Without such a box, the results are handed over directly.
- **Put the mouse on a line** to see what it carries: data, functions and constants, each with its one-line description. After a dot, you see only what goes to the script at the end.
- **Pick an end script** in the list to see only what leads to that one result.

For your own project, name the folders of the steps in a [settings file](example/fruits/flowdox.toml), and say in each script where its data comes from and what it saves:

```python
"""Train a model that remembers the average fruit of each kind.

Reads: features.json (written by features/extract_features.py)
Saves: average.json  the trained model, one average fruit per kind
"""
```

What a docstring says can be wrong, so `--check` compares every arrow with the code. [What you need for this view](docs/details.md#which-view-a-project-starts-with), and [all its rules](docs/details.md#the-data-flow-view).

### Find what is not documented

The terminal and `report.md` list every function without a description, with file and line. On the page, each description says where it comes from: **[written]** is in the code, **[missing]** is not there yet.

For the list alone, without drawings:

```
flowdox path/to/your/repo --no-page --out path/to/results
```

### Keep the descriptions to read later

Each run also saves all descriptions as text files, in the folder `descriptions` of your results. You do not need them to use the page. They are there to search all descriptions at once, or to give them to somebody as text.

| In `descriptions` | What it has |
|---|---|
| `index.md` | the list of all files, start here |
| `project/` | one file for each of your files: every function with its line number, its full description, and whether it is written or missing |
| `library/` | one file for each library you use, such as `math.md`: the library's own description, the link to its online page, and where your code uses it |

### Check that the drawings are right

You should not have to trust a drawing. This compares each one with other tools that read the same code in their own way:

```
flowdox path/to/your/repo --out path/to/results --check
```

**You should see** a table at the end. This one is from `flowdox . --folders example/shop example/kettle --out results --check`:

```
Checks                                                       same   wrong   look yourself
      Every statement is drawn once, Python (coverage.py)       4       0               0
      Yes and no are not swapped, Python (PythonTA)             3       0               0
      Order of the steps, Python (PythonTA)                     4       0               0
      Lines between files, Python (pyreverse)                   1       0               0
      Calls between functions, Python (pyan)                    2       0               0
      Every statement is drawn once, C (Clang)                  3       0               1
      ...
```

- **wrong** means that the drawing and the code differ. The report says where, for example "line 25 is missing in the drawing".
- **look yourself** means **not verified, visual inspection required**. No tool could check this place, for example because a compiler leaves out one side of an `#if`. Open the drawing next to the code and compare: put the mouse on a box to see its lines in the code.

Every function says on its page how it was checked. For C you also need [GCC](https://gcc.gnu.org) (on a Mac, the command `gcc` is Apple's Clang, [Homebrew](https://formulae.brew.sh/formula/gcc) has the real one), and often the compiler options of your project in a [settings file](docs/details.md#settings-file).

### Print it

Print the page from the browser. Menu and explanations are left out, and each sheet is one A4 page. A pipeline is made smaller until it fits on one page.

## Limits

These are things flowdox cannot do yet:

- **Not everything can be checked.** Functions with `try` or `match`, and parts of an `#if` that your build leaves out, need your eyes. They are marked.
- **Python and C only.** C++ is not read.
- **One repository at a time.** Submodules are not drawn together with the repository they are in.
- **Only what is in the text of the code.** It does not see a file that is started by its name. That one script reads what another one saved is drawn only when the docstring says so, and the settings file has the part `[dataflow]`.
- **Constants in Python only**, written in capitals and set once at the top of a file. The page shows what the code says, such as `RATE / STEP`, and does not calculate it.
- **No hover text on methods of a variable**, such as `x.mean()`. What `x` is becomes known only when the code runs.
- **Some C cannot be read**, when an `#if` cuts a statement in half. The report and the page say where.
- **A large project has crowded views.** It starts with its folders, but **All files** can still be too much to follow. Open a folder or pick an end script instead.
- **It uses the internet** to find links. The names of the libraries, and of the C functions that are not yours, are sent to their documentation sites. `--offline` turns this off.

Tested on Windows 11 with Python and C projects, the largest with about 700 functions. On Ubuntu 24.04 and 26.04, the tests and the examples ran in Docker. On macOS 26 with Apple Silicon, they ran too, except the check of the step order in C, because no real GCC was installed there.

## Read more

| Page | What is in it |
|---|---|
| [docs/checks.md](docs/checks.md) | how the drawings are checked, and how to compare by hand |
| [docs/details.md](docs/details.md) | results, settings file, which view a project starts with, where descriptions and links come from, how C is read |
| [example/flowdox.toml](example/flowdox.toml) | a settings file with every option explained |
| `flowdox --help` | all options of the command |

## Who does what

flowdox joins several tools. The ones that check are not the ones that draw:

| Step | Python | C |
|---|---|---|
| **Make the drawing** | starts in the script [`py_reader.py`](flowdox/py_reader.py) | starts in the script [`c_reader.py`](flowdox/c_reader.py) |
| Read the code | `ast`, part of Python | tree-sitter |
| Find who calls whom | `symtable`, part of Python | the names tree-sitter finds, looked up in your files |
| Find which file uses which | `import` lines | `#include` lines |
| Describe library functions, with a link | the installed library, and the function index that Sphinx adds to documentation sites | the Linux man-pages |
| Place the files | flowdox | the same |
| Place the steps of a function | flowdox | the same |
| Find who reads the results of whom | the docstrings | the comment at the top of the file |
| **Check the drawing** (`--check`) | done by the script [`check_py.py`](flowdox/check_py.py) | done by the script [`check_c.py`](flowdox/check_c.py) |
| Every statement is drawn once | coverage.py | Clang |
| Yes and no are not swapped | PythonTA | Clang |
| The steps are in the right order | PythonTA | GCC |
| The lines between files are right | pyreverse | Clang |
| The calls between functions are right | pyan | Clang |
| The arrows of the data flow are right | flowdox, with the file names and functions in the code | the same |
| All functions and decisions are found | covered by the first three checks | lizard |
| What no tool can confirm | marked "not verified, visual inspection required" | the same |

[How the checks work, and how to compare by hand](docs/checks.md).

## Licence

[MIT](LICENSE). You may use, change and share it, also in commercial projects, as long as the copyright notice stays with it. The tools flowdox works with are installed separately and keep their own licences.

## References

- **Style:** [code2flow](https://github.com/scottrogowski/code2flow) (Scott Rogowski), flowchart shapes of [ISO 5807](https://www.iso.org/standard/11955.html), rows after [Coffman and Graham, 1972](https://doi.org/10.1007/BF00288685), lines between files after [Lee, 1961](https://doi.org/10.1109/TEC.1961.5219222) and [Hart, Nilsson and Raphael, 1968](https://doi.org/10.1109/TSSC.1968.300136)
- **Reading code:** [Python `ast`](https://docs.python.org/3/library/ast.html) and [`symtable`](https://docs.python.org/3/library/symtable.html), [tree-sitter](https://tree-sitter.github.io) with [tree-sitter-c](https://github.com/tree-sitter/tree-sitter-c)
- **Descriptions and links:** [Sphinx](https://www.sphinx-doc.org), [Linux man-pages](https://man7.org/linux/man-pages/)
- **Checks:** [coverage.py](https://coverage.readthedocs.io) (Ned Batchelder), [PythonTA](https://github.com/pyta-uoft/pyta) (University of Toronto), [pyreverse](https://github.com/pylint-dev/pylint) (Pylint), [pyan](https://github.com/Technologicat/pyan) (Juha Jeronen and others), [Clang](https://clang.llvm.org), [GCC](https://gcc.gnu.org), [lizard](https://github.com/terryyin/lizard) (Terry Yin)
- **Also compared:** [pyflowchart](https://github.com/cdfmlr/pyflowchart) (CDFMLR)
