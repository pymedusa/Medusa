# coding=utf-8
"""Regression checks for references and path parameters in the API contract."""

import re
from pathlib import Path

import pytest

import yaml


@pytest.fixture
def description():
    path = Path(__file__).resolve().parents[1] / 'dredd' / 'api-description.yml'
    with path.open(encoding='utf-8') as stream:
        return yaml.safe_load(stream)


def test_references_have_no_ignored_siblings(description):
    def check(value, location):
        if isinstance(value, dict):
            if '$ref' in value:
                assert len(value) == 1, 'Ignored reference siblings at {0}'.format(location)
                target = description
                for part in value['$ref'].removeprefix('#/').split('/'):
                    target = target[part]
            for key, child in value.items():
                check(child, '{0}/{1}'.format(location, key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                check(child, '{0}/{1}'.format(location, index))

    check(description, '')


def test_path_parameters_match_url_placeholders(description):
    for path, operations in description['paths'].items():
        placeholders = set(re.findall(r'{([^}]+)}', path))
        for method, operation in operations.items():
            names = set()
            for parameter in operation.get('parameters', []):
                if '$ref' in parameter:
                    parameter = description['parameters'][parameter['$ref'].rsplit('/', 1)[-1]]
                if parameter.get('in') == 'path':
                    assert parameter.get('required'), (path, method, parameter)
                    names.add(parameter['name'])
            assert names == placeholders, (path, method, names, placeholders)
