"""The pages keep their word: the commands on the front page work, links lead to a file, a record has its day.

The first test looks at the pages of this repository. The other tests make a small repository
with one mistake in it, and check that the mistake is seen.
"""
import contextlib
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
MOST_LINES = 80
MOST_SECONDS = 30  # for all commands of the front page together
DAY = r"\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])"
# A day, a commit or the number of a run, and the word that speaks about one home.
NOT_ON_A_LIVING_PAGE = rf"\b{DAY}\b|\b[0-9a-f]{{7,}}\b|\b[Oo]ur\b"

# Programs that use the network look at these names to find the way. Nobody answers at this address.
NO_NETWORK = dict.fromkeys(
    ["http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"], "http://127.0.0.1:9")
NO_NETWORK.update(no_proxy="", NO_PROXY="")  # These two would list places that need no such way.

# The commands see this name. So the test notices when one of them starts it again. That would never end.
RUNNING = "FRONT_PAGE_TEST_IS_RUNNING"


def problems(root, seconds=MOST_SECONDS):
    """Return a text for each mistake on the front page and on the pages in docs."""
    found = []
    for page in [root / "README.md", *sorted((root / "docs").rglob("*.md"))]:
        text = page.read_text(encoding="utf-8")
        if root / "docs/records" in page.parents:
            faults = [missing_day(page.name, text)]
        else:
            faults = [dead_links(page.parent, text), words_of_one_day(text)]
        if page == root / "README.md":
            faults += [too_long(text), wrong_command(root, text, seconds)]
        found += [f"{page.relative_to(root)} {fault}" for fault in faults if fault]
    return found


# Each check returns what is wrong, or nothing.

def missing_day(name, text):
    day = re.search(DAY, name)
    if not day or day[0] not in text.partition("\n")[0]:
        return "needs its day, like 2026-12-27, in its name and in its first line"


def dead_links(folder, text):
    links = re.findall(r'\]\(([^)\s]+)|^\s*\[[^\]]+\]:\s*(\S+)|(?:href|src)="([^"]+)', text, re.M)
    files = ["".join(link).split("#")[0] for link in links]
    gone = [file for file in files if not re.match("[a-z]+:", file) and not (folder / file).exists()]
    if gone:
        return f"has a link to a file that is not there: {', '.join(gone)}"


def words_of_one_day(text):
    text = re.sub(rf"records/{DAY}", "", text)  # A link to a record is fine.
    words = re.findall(NOT_ON_A_LIVING_PAGE, text)
    if words:
        return f"is a living page, but it says: {', '.join(words)}"


def too_long(text):
    lines = len(text.splitlines())
    if lines > MOST_LINES:
        return f"has {lines} lines, more than {MOST_LINES}"


def wrong_command(root, text, seconds):
    """Run the commands one after the other in a copy of the repository. Name the first that goes wrong."""
    commands = commands_in(text)
    if not commands:
        return "has no command in a block that is marked sh"
    if RUNNING in os.environ:
        return "has a command that starts this test again"
    with tempfile.TemporaryDirectory() as place:
        copy, screen, worked = (Path(place, name) for name in ("copy", "screen", "worked"))
        shutil.copytree(root, copy, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        worked.touch()
        # One shell for all, like the terminal of a reader. Each command that works adds a line to a file.
        # bash -e goes on after `false && true`, so the shell looks at the result of each command as well.
        script = "".join(f"{command}\n[ $? = 0 ]\necho >> '{worked}'\n" for command in commands)
        something_runs = run(script, copy, screen, seconds)
        number = len(worked.read_text())
        if something_runs or number < len(commands):
            fault = "does not end in time" if something_runs else "ends with an error"
            command = [*commands, "something that was started and left behind"][number]
            return f"has a command that {fault}: {command}\n{screen.read_text(errors='replace')[-2000:]}"


def commands_in(text):
    """Return each line of the blocks that are marked sh. One line is one command."""
    commands, mark = [], None  # mark is the word after the opening ```, or None outside of a block
    for line in map(str.strip, text.splitlines()):
        if line.startswith(("```", "~~~")):
            mark = line.strip("`~ ").partition(" ")[0] if mark is None else None
        elif mark == "sh" and line and not line.startswith("#"):
            commands.append(line)
    return commands


def run(script, folder, screen, seconds):
    """Run a script, and after some seconds stop all that is left of it. Return whether something was left."""
    # No file may grow over 10 MB. So a program that prints without end does not fill the disk.
    script = "ulimit -f 10000\n" + script
    # stdin stays open and nobody types. So a program that waits for input does not end.
    with screen.open("w") as output, subprocess.Popen(
            ["bash", "-eo", "pipefail", "-c", script], cwd=folder, env={**os.environ, **NO_NETWORK, RUNNING: "yes"},
            stdin=subprocess.PIPE, stdout=output, stderr=output, start_new_session=True) as shell:
        with contextlib.suppress(subprocess.TimeoutExpired):
            shell.wait(timeout=seconds)
        try:
            os.killpg(shell.pid, signal.SIGKILL)
        except ProcessLookupError:
            return False
        return True


class PagesTest(unittest.TestCase):
    def test_the_pages_of_this_repository_have_no_mistake(self):
        found = problems(ROOT)
        if found:
            self.fail("\n".join(found))


class MistakesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write("docs/more.md", "[back](../README.md#example) [record](records/2026-01-02-example.md)\n")
        self.write("docs/records/2026-01-02-example.md", "# Record of 2026-01-02\n")
        self.write_commands("echo fine")

    def write(self, name, text):
        page = self.root / name
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(text, encoding="utf-8")

    def write_commands(self, *commands, end=""):
        self.write("README.md", "\n".join(["# Example", "[more](docs/more.md)", "```sh", *commands, "```", end]))

    def assert_fine(self):
        self.assertEqual(problems(self.root), [])

    def assert_one_problem(self, words, seconds=MOST_SECONDS):
        found = problems(self.root, seconds)
        self.assertEqual(len(found), 1, found)
        self.assertIn(words, found[0])
        self.assertLess(len(found[0]), 2500)

    def test_a_command_that_ends_with_an_error_is_red_and_is_named(self):
        for command in ("python3 not-there.py", "false | cat", "false; true", "false && true", "exit 0",
                        r"printf '\377'; false", "dd if=/dev/zero bs=1024 count=20000"):
            with self.subTest(command=command):
                self.write_commands("echo first", command, "echo last")
                self.assert_one_problem(f"README.md has a command that ends with an error: {command}\n")
        self.write_commands("seq 999; false")
        self.assert_one_problem("\n998\n999\n")  # The end of what it prints is shown.
        self.write("README.md", "- Then type:\n\n  ~~~ sh example\n  false\n  ~~~\n")
        self.assert_one_problem("ends with an error: false")

    def test_a_command_that_does_not_end_is_stopped_and_is_red(self):
        sign_of_life = self.root / "life"
        command = f"(for i in $(seq 99); do sleep 0.1; echo >> '{sign_of_life}'; done) | cat"
        self.write_commands("echo first", command)
        self.assert_one_problem(f"README.md has a command that does not end in time: {command}\nfirst", seconds=2)
        before = sign_of_life.read_text()
        time.sleep(0.5)
        self.assertEqual(sign_of_life.read_text(), before, "it still runs")
        # One waits for the keyboard, the other one is left behind.
        for command, name in (("cat", "cat"), ("sleep 99 > /dev/null 2>&1 &", "something that was started")):
            with self.subTest(command=command):
                self.write_commands(command)
                self.assert_one_problem(f"does not end in time: {name}", seconds=2)

    def test_a_block_that_is_not_marked_sh_is_not_run(self):
        for mark in ("", "text", "json", "bash", "shell"):
            with self.subTest(mark=mark):
                self.write_commands("echo fine", end=f"```{mark}\nfalse\n```\n")
                self.assert_fine()

    def test_a_front_page_without_any_command_is_red(self):
        for page in ("# Example\n", "```sh\n\n# only a remark\n```\n", "```text\necho fine\n```\n"):
            with self.subTest(page=page):
                self.write("README.md", page)
                self.assert_one_problem("README.md has no command")

    def test_a_front_page_with_more_than_80_lines_is_red(self):
        self.write_commands("echo fine", end="\n" * 75)
        self.assert_fine()
        self.write_commands("echo fine", end="\n" * 76)
        self.assert_one_problem("README.md has 81 lines")

    def test_a_record_without_a_date_in_its_name_is_red(self):
        for name in ("example", "old/example", "2026-13-01", "2026-01-32"):
            with self.subTest(name=name):
                self.write(f"docs/records/{name}.md", "# Record of 2026-01-02, not of 2026-13-01 or 2026-01-32\n")
                self.assert_one_problem(f"docs/records/{name}.md needs its day")
                (self.root / f"docs/records/{name}.md").unlink()

    def test_a_record_without_a_date_in_its_first_line_is_red(self):
        for text in ("", "# Record\n2026-01-02\n", "# Record of 2026-01-03\n"):
            with self.subTest(text=text):
                self.write("docs/records/2026-01-02-example.md", text)
                self.assert_one_problem("docs/records/2026-01-02-example.md needs its day")

    def test_a_link_to_a_file_that_is_not_there_is_red(self):
        for link in ("[a](docs/gone.md)", "[a]: docs/gone.md", '<a href="docs/gone.md">'):
            with self.subTest(link=link):
                self.write_commands("echo fine", end=link)
                self.assert_one_problem("README.md has a link to a file that is not there: docs/gone.md")

    def test_a_living_page_with_words_for_one_day_is_red(self):
        for words in ("2026-01-02", "1a2b3c4", "52128650012", "our"):
            with self.subTest(words=words):
                self.write_commands("echo fine", end=f"see {words}")
                self.assert_one_problem(f"README.md is a living page, but it says: {words}")

    def test_the_commands_run_one_after_the_other_in_a_copy(self):
        self.write(".git/config", "")
        (self.root / "bazel-out").symlink_to("not-there")  # Bazel leaves such links behind.
        self.write_commands("test ! -e .git", "echo hello > new.txt", "cd docs", "grep hello ../new.txt", "test -f more.md")
        self.assert_fine()
        self.assertFalse((self.root / "new.txt").exists())

    def test_a_command_that_needs_the_network_is_red(self):
        self.write_commands('[ "$HTTPS_PROXY$NO_PROXY" = "$https_proxy$no_proxy" ]',
                            "python3 -c \"import urllib.request as web; web.urlopen('http://example.com')\"")
        with patch.dict(os.environ, no_proxy="*", NO_PROXY="example.com"):
            self.assert_one_problem("refused")

    def test_a_command_that_starts_this_test_again_is_red(self):
        self.write_commands(f'[ "${RUNNING}" = yes ]')
        self.assert_fine()
        with patch.dict(os.environ, {RUNNING: "yes"}):
            self.assert_one_problem("starts this test again")


if __name__ == "__main__":
    unittest.main()
