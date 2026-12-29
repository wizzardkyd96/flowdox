"""Shows flowdox in two steps: draw a tiny project, change it, draw it again.

Run it with: python example/demo.py
It makes the folder flowdox_demo next to where you are, opens the page in your browser, waits for Enter, changes the
code like you would in an editor, and draws it again.
"""
import subprocess
import sys
import webbrowser
from pathlib import Path

WALK = '''"""Say what to wear for a walk."""
import math
import statistics


def feels_like(temperature, wind):
    return temperature - math.sqrt(wind)


def advice(temperatures, wind):
    """Choose the clothes for the day."""
    mean = statistics.mean(temperatures)
    if feels_like(mean, wind) < 10:
        return "coat"
    return "shirt"
'''

WALK_CHANGED = '''"""Say what to wear for a walk."""
import math
import statistics


def feels_like(temperature, wind):
    """Lower the temperature when there is wind."""
    return temperature - math.sqrt(wind)


def advice(temperatures, wind, rain=False):
    """Choose the clothes for the day."""
    mean = statistics.mean(temperatures)
    if rain:
        return "rain jacket"
    if feels_like(mean, wind) < 10:
        return "coat"
    return "shirt"
'''

WEEK = '''"""Plan the clothes for a whole week."""
from walk import advice


def plan(days):
    """Collect the advice of every day."""
    clothes = []
    for day in days:
        clothes.append(advice(*day))
    return clothes
'''


def draw(base: Path):
    """Run flowdox like in a terminal."""
    print("\n> flowdox walk --out page --check\n", flush=True)
    subprocess.run([sys.executable, "-m", "flowdox", "walk", "--out", "page", "--check"], cwd=base)
    webbrowser.open((base / "page" / "index.html").as_uri() + "#A1:advice")


def main():
    """Draw, change, draw again."""
    base = Path.cwd() / "flowdox_demo"
    folder = base / "walk"
    if base.exists():
        sys.exit(f"{base} is already there, delete it or start the demo in another folder")
    folder.mkdir(parents=True)
    (folder / "walk.py").write_text(WALK, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    draw(base)
    print("\nThe page is open. Put the mouse on feels_like: it has no description. Put it on statistics.mean and click.")
    input("Press Enter to change the code ... ")
    (folder / "walk.py").write_text(WALK_CHANGED, encoding="utf-8")
    (folder / "week.py").write_text(WEEK, encoding="utf-8")
    draw(base)
    print("\nThe drawing now asks about rain, feels_like has a description, and Full view shows the new file week.py.")
    print(f"Now you: change the code in {folder}, open a terminal in {base} and run the command from above.")


if __name__ == "__main__":
    main()
