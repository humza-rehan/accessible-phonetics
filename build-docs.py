"""Make the plain-text docs in release-docs from the HTML user guide.

addon/doc/en/readme.html is the one guide to edit. This writes:
  release-docs/ReadMe - Install and User Guide.txt  (same words, plain text)
  release-docs/ipa-symbols-list.txt                 (the symbol tables, short)

Usage:  python -X utf8 build-docs.py
"""
import html
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GUIDE = ROOT / "addon" / "doc" / "en" / "readme.html"
GUIDE_TXT = ROOT / "release-docs" / "ReadMe - Install and User Guide.txt"
SYMBOLS_TXT = ROOT / "release-docs" / "ipa-symbols-list.txt"

# Only in the GitHub download, so not in the HTML guide. Goes just before Part 3.
FOLDER_NOTE = """What is in this folder

* The file whose name ends in .nvda-addon: the add-on. This is the only file you need to install.
* ipa-symbols-list.txt: a list of all the symbols, with their keys.
* LICENSE.txt: the licence, GPL version 2."""


class GuideToText(HTMLParser):
	"""Headings become "Part N: ...", lists become * or 1., table rows become one line.
	Skipped: <head>, the contents list, and anything with class="html-only"."""

	def __init__(self):
		super().__init__(convert_charrefs=True)
		self.blocks = []      # (kind, text): kind "li" blocks sit together, others get a blank line
		self.buf = None       # text of the block being read
		self.kind = None
		self.lists = []       # stack of [tag, item count]
		self.skipTags = []    # open tags of a skipped part
		self.href = None
		self.linkStart = 0
		self.part = 0
		self.row = None
		self.lastH2 = None

	def handle_starttag(self, tag, attrs):
		a = dict(attrs)
		if self.skipTags:
			if tag == self.skipTags[-1]:
				self.skipTags.append(tag)
			return
		if tag == "head" or "html-only" in a.get("class", "") or (
				tag == "ul" and self.lastH2 == "Contents"):
			self.skipTags = [tag]
		elif tag in ("h1", "h2", "h3", "p", "caption"):
			self.buf, self.kind = "", tag
		elif tag in ("ul", "ol"):
			self.lists.append([tag, 0])
		elif tag == "li":
			self.lists[-1][1] += 1
			self.buf, self.kind = "", "li"
		elif tag == "tr":
			self.row = []
		elif tag in ("td", "th"):
			self.buf, self.kind = "", "cell"
		elif tag == "a":
			self.href = a.get("href", "")
			self.linkStart = len(self.buf or "")

	def handle_endtag(self, tag):
		if self.skipTags:
			if tag == self.skipTags[-1]:
				self.skipTags.pop()
			return
		if tag == "a" and self.href is not None:
			# A web link keeps its address, unless the text already is the address.
			if self.href.startswith("http") and self.buf[self.linkStart:].strip() != self.href:
				self.buf += " (%s)" % self.href
			self.href = None
		elif tag in ("td", "th") and self.row is not None:
			self.row.append(self.buf.strip())
			self.buf = None
		elif tag == "tr":
			if self.row and self.row[0] != "Symbol":   # skip the header row
				symbol, key, name, example = self.row
				self.blocks.append(("li", "* %s: %s, %s, as in %s" % (symbol, key, name, example)))
			self.row = None
		elif tag in ("ul", "ol"):
			self.lists.pop()
		elif tag == self.kind and self.buf is not None:
			text = " ".join(self.buf.split())
			if tag == "h2":
				self.lastH2 = text
				if text != "Contents":
					self.part += 1
					if self.part == 3:
						self.blocks.append(("p", FOLDER_NOTE))
					self.blocks.append(("p", "Part %d: %s" % (self.part, text)))
			elif tag == "li":
				kind, number = self.lists[-1]
				self.blocks.append(("li", ("%d. " % number if kind == "ol" else "* ") + text))
			else:
				self.blocks.append(("p", text))
			self.buf = self.kind = None

	def handle_data(self, data):
		if not self.skipTags and self.buf is not None:
			self.buf += data

	def text(self):
		lines, previous = [], None
		for kind, text in self.blocks:
			if lines and not (kind == "li" and previous == "li"):
				lines.append("")
			lines.append(text)
			previous = kind
		return "\n".join(lines) + "\n"


def symbolList(source):
	lines = ["Every symbol Accessible Phonetics types, with its key and, where it has one, its name.", ""]
	for caption, body in re.findall(r"<caption>(.*?)</caption>(.*?)</table>", source, re.S):
		lines.append(html.unescape(caption) + ":")
		for symbol, key, name in re.findall(r"<tr><td>(.*?)</td><td>(.*?)</td><td>(.*?)</td>", body):
			lines.append("%s  %s" % (symbol, key) + ("" if name == symbol else "  (%s)" % name))
		lines.append("")
	return "\n".join(lines)


def main():
	source = GUIDE.read_text(encoding="utf-8")
	parser = GuideToText()
	parser.feed(source)
	# The text guide keeps its BOM and Windows line ends, as Notepad users had it.
	with open(GUIDE_TXT, "w", encoding="utf-8-sig", newline="\r\n") as f:
		f.write(parser.text())
	with open(SYMBOLS_TXT, "w", encoding="utf-8", newline="\n") as f:
		f.write(symbolList(source))
	print("Wrote", GUIDE_TXT.name, "and", SYMBOLS_TXT.name)


if __name__ == "__main__":
	main()
