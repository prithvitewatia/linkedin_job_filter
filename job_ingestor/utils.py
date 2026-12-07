import logging
from urllib.parse import urlencode
from html.parser import HTMLParser
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


logger = logging.getLogger(__name__)

GREENHOUSE_DEPARTMENT_API_FORMAT = (
  "https://boards-api.greenhouse.io/v1/boards/%s/departments"
)


class _HTMLTextParser(HTMLParser):
  BLOCK_TAGS = {"br", "p", "div", "li", "tr", "h1", "h2", "h3"}

  def __init__(self):
    super().__init__(convert_charrefs=True)
    self.parts = []

  def handle_starttag(self, tag, attrs):
    if tag.lower() in self.BLOCK_TAGS:
      self.parts.append("\n")

  def handle_endtag(self, tag):
    if tag.lower() in self.BLOCK_TAGS:
      self.parts.append("\n")

  def handle_data(self, data):
    self.parts.append(data)

  def text(self):
    return " ".join(" ".join("".join(self.parts).split()).split())


def html_to_text(value):
  if not value:
    return ""
  parser = _HTMLTextParser()
  parser.feed(value)
  parser.close()
  return parser.text()


def _fetch_json(url):
  request = Request(
    url,
    headers={
      "Accept": "application/json",
      "User-Agent": "RoleRadar/0.1 (+https://github.com/prithvitewatia/linkedin_job_filter)",
    },
  )
  try:
    with urlopen(request, timeout=30) as response:
      payload = response.read(15 * 1024 * 1024 + 1)
  except (HTTPError, URLError, TimeoutError) as exc:
    raise RuntimeError(f"ATS request failed for {url}: {exc}") from exc
  if len(payload) > 15 * 1024 * 1024:
    raise RuntimeError(f"ATS response exceeded 15 MB: {url}")
  try:
    return json.loads(payload.decode("utf-8"))
  except (UnicodeDecodeError, json.JSONDecodeError) as exc:
    raise RuntimeError(f"ATS returned invalid JSON for {url}") from exc


def _get_departments_using_greenhouse(board_slug):
  api_url = GREENHOUSE_DEPARTMENT_API_FORMAT % board_slug
  query_params = {
    "render_as": "tree"
  }
  api_url = f"{api_url}?{urlencode(query_params)}"
  api_response = _fetch_json(api_url)
  return api_response["departments"]

def _build_node_tree(node, visited):
  """Recursively convert a Greenhouse department tree node into {name: {child_name: ...}}."""
  dept_id = node.get("id")
  dept_name = str(node.get("name", "")).strip()
  if not dept_name:
    return {}

  # Guard against malformed cycles in upstream department graphs
  guard_key = dept_id if dept_id is not None else dept_name
  if guard_key in visited:
    return {dept_name: {}}

  next_visited = visited | {guard_key}
  children_list = node.get("children") or node.get(
    "child_departments") or []

  children_dict = {}
  for child in children_list:
    if isinstance(child, dict):
      child_tree = _build_node_tree(child, next_visited)
      for k, v in child_tree.items():
        if k in children_dict and isinstance(children_dict[k],
                                             dict) and isinstance(v,
                                                                  dict):
          children_dict[k].update(v)
        else:
          children_dict[k] = v

  return {dept_name: children_dict}

def _build_department_tree(departments):
  """
  Build {dept_name: {child_name: ...}} from api_result['departments']"""
  tree = {}
  for dept in departments:
    if not isinstance(dept, dict):
      continue
    node_tree = _build_node_tree(dept, set())
    for k, v in node_tree.items():
      if k in tree and isinstance(tree[k], dict) and isinstance(v, dict):
        tree[k].update(v)
      else:
        tree[k] = v
  return tree

def get_all_departments_for_company(source_row):
  # TODO: currently for greenhouse only
  if source_row["provider"]=="greenhouse":
    try:
      all_departments = _get_departments_using_greenhouse(source_row["board_slug"])
      dept_tree=_build_department_tree(all_departments)
      return dept_tree
    except:
      return {}

  return None







