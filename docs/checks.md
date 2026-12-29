# How the drawings are checked

Which tool answers which question is in the [README](../README.md#who-does-what). This page explains how they know it, and what you have to check yourself.

`flowdox path/to/repo --out results --check` runs every check that fits. A tool that is not installed is not an error, its functions are then listed as **not verified, visual inspection required**. Install the Python packages with `pip install -e ".[check]"`. GCC is a program of its own. When the command `gcc` is Apple's Clang, as on a Mac, flowdox looks for a GCC with its version in the name, such as `gcc-16`.

## How each tool knows

None of these tools runs your code. Each one reads it in its own way, and flowdox compares the result with the finished drawing.

| Tool | How it knows | What flowdox compares |
|---|---|---|
| coverage.py | Python translates the file into its internal instructions (bytecode) and stores the line number with each of them. coverage.py [collects these numbers](https://coverage.readthedocs.io/en/latest/howitworks.html) | the lines of all statements with the lines in the drawing |
| PythonTA | builds a [control flow graph](https://www.cs.toronto.edu/~david/pyta/cfg/): blocks of statements, with arrows to what can come next. The arrows of a condition say whether it holds | which line can follow which, and the first line after yes and after no |
| pyreverse | reads the `import` lines of all files and works out which file they mean | the arrows between files |
| pyan | reads the names in every function and works out what they stand for. It guesses when a variable can be several things | the calls between your functions |
| Clang | reads the file like a compiler, with your compiler options, and gives the tree of all statements. It opens every included file on the way | the lines of all statements, the two sides of every `if`, the includes and the calls |
| GCC | compiles the file and [writes down](https://gcc.gnu.org/onlinedocs/gcc/Developer-Options.html) its own control flow graph, with line numbers | which line can follow which |
| lizard | goes through the words of the file without compiling it and counts functions, conditions and loops | the number of functions, and of decisions in each |

The Python tools are not fully independent: all of them start from Python's own way to read a file. An error in Python itself would not be found, a statement or arrow that flowdox forgets would.

## What stays for your eyes

- Python functions with `try`, `match` or `async`, because PythonTA links them differently or does not know them.
- C code that your build leaves out, because a compiler sees only one side of every `#if`.
- Calls where pyan and flowdox differ. pyan guesses what a variable is, so either of the two can be right.
- The descriptions. No tool knows whether a docstring says the truth.

## Compare by hand

1. Open the function on the page and its code next to it.
2. Put the mouse on a box to see its lines in the code. Each statement of the function must be in exactly one box.
3. The lines directly below an `if` must be on the side of "yes", the `else` on the side of "no".
4. Follow the arrows: after each box comes the line that runs next.

## Test it further

To compare the drawn calls of one Python file with a real run: `python -m flowdox.trace settings.toml ID driver.py`. `driver.py` is a small file of yours that runs the functions.

The tests of flowdox break drawings on purpose and make sure that the checks find it: `pip install -e ".[check,test]"`, then `python -m pytest`.
