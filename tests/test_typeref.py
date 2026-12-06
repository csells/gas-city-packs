"""Every isType the skill sends names a TypeRef ({'type': ...}), as the endpoint on BDP's #653 draft requires: it
refuses a bare-string isType with 400 (sb8 plan 0024, the #653 port; the staged endpoint, 2026-12-06)."""
import pathlib,re,unittest
SCRIPTS=pathlib.Path(__file__).resolve().parents[1]/'packs/chrisbot/agents/chris/skills/chris-bot/scripts'
class TypeRefs(unittest.TestCase):
 def test_every_is_type_names_a_typeref(self):
  found=0
  for script in sorted(SCRIPTS.glob('*.py')):
   text=script.read_text()
   for m in re.finditer(r"""'kind'\s*:\s*'is-type'\s*,\s*'type'\s*:\s*(.)|condition\(\s*'is-type'\s*,\s*type\s*=\s*(.)""",text):
    found+=1
    self.assertEqual(m.group(1) or m.group(2),'{',f'{script.name}: an isType with a bare string at {text[m.start():m.start()+90]!r}')
  self.assertGreater(found,0,'the scripts send isType somewhere')
if __name__=='__main__':unittest.main()
