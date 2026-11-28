"""Legacy server-rendered utility pages do not boot the retired Vue runtime."""
from pathlib import Path
from types import SimpleNamespace

from mako.lookup import TemplateLookup
import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('theme', ['dark', 'light'])
@pytest.mark.parametrize('template,expected', [
    ('genericMessage.mako', 'Operation completed'),
    ('markdown.mako', 'Release notes'),
    ('500.mako', 'Example failure'),
    ('apiBuilder.mako', 'commands_list'),
])
def test_utility_templates_render_without_frontend_runtime(theme, template, expected):
    lookup = TemplateLookup(directories=[str(ROOT / 'themes' / theme / 'templates')])
    rendered = lookup.get_template(template).render(
        title='Medusa', base_url='/medusa/', sbPID=123, subject='Operation completed',
        message='Ready', data='Release notes', commands={}, episodes={}, apikey='test', shows=[],
        backtrace=SimpleNamespace(traceback=[('example.py', 12, 'example', 'raise ValueError()')],
                                  error=ValueError('Example failure')),
    )
    assert expected in rendered
    assert '<base href="/medusa/">' in rendered
    assert 'jquery' not in rendered.lower()
    assert 'new Vue' not in rendered
    assert 'v-cloak' not in rendered
    assert 'js/vendors.js' not in rendered
    assert 'js/index.js' not in rendered
    if template == 'apiBuilder.mako':
        assert 'js/apibuilder.js' in rendered
    if template == '500.mako':
        assert '<details' in rendered


@pytest.mark.parametrize('theme', ['dark', 'light'])
def test_packaged_utility_scripts_have_no_jquery_runtime(theme):
    scripts = list((ROOT / 'themes' / theme / 'assets' / 'js').rglob('*.js'))
    assert [path.name for path in scripts] == ['apibuilder.js']
    assert 'jquery' not in scripts[0].read_text().lower()
