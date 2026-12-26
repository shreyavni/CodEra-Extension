import re


def parse_patch_with_line_numbers(patch: str) -> tuple[str, set[int]]:
  """
    Reads a unified git diff and returns:
    1. numbered_diff: Diff text annotated with [L<number>] so the LLM knows exact line numbers.
    2. valid_lines: Set of valid new-file line numbers GitHub accepts for inline comments.
    """
  if not patch:
    return "", set()

  numbered_lines = []
  valid_lines = set()
  new_line = 0

  hunk_header_re = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")

  for line in patch.splitlines():
    match = hunk_header_re.match(line)
    if match:
      new_line = int(match.group(1))
      numbered_lines.append(line)
      continue

    if line.startswith("-"):
      # Deleted line: exists only in old file, do not increment new_line
      numbered_lines.append(f"[DEL] {line}")
    elif line.startswith("+"):
      # Added line: valid target for inline review comment
      numbered_lines.append(f"[L{new_line}] {line}")
      valid_lines.add(new_line)
      new_line += 1
    else:
      # Unchanged context line
      numbered_lines.append(f"[L{new_line}] {line}")
      valid_lines.add(new_line)
      new_line += 1

  return "\n".join(numbered_lines), valid_lines
