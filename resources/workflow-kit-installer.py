from __future__ import annotations

import argparse
import contextlib
import csv
import ctypes
import datetime
import hashlib
import io
import json
import lzma
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any


PACKAGE = "gitlab-workspace-kit"
BUNDLE_SCHEMA = "gitlab-workspace-kit/v1"
INDEX_SCHEMA = "gitlab-workspace-kit-bundle/v1"
VERSION = '3.1.0'
KIT_EXTENSION_FILES = {'.agents/gitlab-workspace-kit/references/bmad-entrypoints.json': 'da97342a19cd2cbd01b02dc6c653d6d8c8441fb1534835c08e6cb123d4863d0c',
 '.agents/gitlab-workspace-kit/references/bmad-execution.md': 'ea07f47bcefc8fbf20b0076c4c6dc627281fd7501a64184cb26c25a23cf4aabe',
 '.agents/gitlab-workspace-kit/references/review-launch.md': '1d41e6e4678a3fc10598d35c65e45f8cb7891716b03b4c1cc22cdf2a154823c3',
 '.agents/gitlab-workspace-kit/references/reviewer-execution.md': '1dffbd31a1f4fb75eb90cf81ba0b846960e1ec5bed0224a7d1761002e3e95593',
 '.agents/gitlab-workspace-kit/references/workflow-group.md': '7581d754a8e6735716c48ec13ab61c4068ce81d56ee9b3a7d508457d2093aab0',
 '.agents/gitlab-workspace-kit/references/workflow-repository.md': '2a73d1487c3efbb78487d5874465361eabfe592dfb81430a45f9d00d24b15d80',
 '.agents/gitlab-workspace-kit/review_launch.py': '7fa04df2a94c0ba474e3a3c270b190188dd383687b92480c25479dc4e674b51b',
 '.agents/gitlab-workspace-kit/run.py': '90e479f198f331cb007c96701656e188dc9f8a25a1bfaea73f5fc7bc4ba154c7',
 '.agents/gitlab-workspace-kit/runner-capabilities.json': 'ac948e93316136a9d0cca4ed1212d76d166278ed5816234977cebf05da7da27d'}
BMAD_RUNTIME_FILES = {'_bmad/_licenses/LICENSE': 'e24aa0eac38f8ccfe4a27854741efa48825c5c52518edb5ab7b2730b5fb24f6f',
 '_bmad/_licenses/TRADEMARK.md': 'a0faa2e51f1e3434731239dbaf447a8a67d02c21d70e393d05fd8d35a8cb0648',
 '_bmad/_workflowkit_wheels/jinja2-3.1.6-py3-none-any.whl': '85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67',
 '_bmad/_workflowkit_wheels/markupsafe-3.0.3-py3-none-any.whl': '3216189a34a734835937300bb1ed0c7f0da925cc32c1dc8c1398001c9caf177a',
 '_bmad/_workflowkit_wheels/pyyaml-6.0.5-py3-none-any.whl': '457b3ea3d6a57cf9db436c2cbac1a5aabd40d21e8cf4cee795638bdda0a17c04',
 '_bmad/config.toml': '5b1ba8bcb71725d4f2e4c5331f39502bfa944e4e2f0c9f34b194685c7ea29d9b',
 '_bmad/custom/.gitignore': '973b03a33f142c22cf9b65be285bebadd85790b6b55be04637d2f8c716f58fab',
 '_bmad/method/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
 '_bmad/method/scripts/spec_lint.py': '633778fdd3901320573633e203beaae7ea19708c471a0095428b204782dd0b08',
 '_bmad/method/scripts/tickets.py': '5d29d13c9f117a7fc1da0473f73083d8090820a4797122f41f93c7d9791b4e27',
 '_bmad/render/.gitignore': '240a3e0d37d2e86b614063f5347eb02d4f99ca6c254de6b82871ff8d95532a7d',
 '_bmad/scripts/bmod_utils.py': 'dc9d53277fa3ad48626a75b3ce47eed67384d0c127da1fed0ff235187cd7ea0e',
 '_bmad/scripts/config_utils.py': 'b49145a92b17429db6f849d3570fcb4e916b781b076cd68671ca46f577e292bb',
 '_bmad/scripts/detect_env.py': '13fe4dc3aaaaa6559b67dc1a7796e18ed6e622abe2a98dd66347a2c882eb7edf',
 '_bmad/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
 '_bmad/scripts/knowledge.py': '5f727246a9d01e3c00318c94d37f013455b9be6af88635435007aad7c84e37df',
 '_bmad/scripts/list_templates.py': '5ad9164ed396fc8382a67ea3f86ea5d7737db5cfcd86a3dfe73692441899ff84',
 '_bmad/scripts/render_skill.py': 'e9f598afb5284f217d3f4a69927d14f41e9f61235a6fffdfe28661e66adf0988',
 '_bmad/scripts/resolve_config.py': '52ddd2699d2777f3250bafddcb8eb1979b64ca2b23e908ccfe7fda31e5ca682f',
 '_bmad/scripts/resolve_customization.py': '272a16082e13e69fb63e78895c5459a7e0a5244809af8092cbf4a76000567a73',
 '_bmad/scripts/roster.py': '1694c771f564b248e2e7d981b53509f68529598f4bb0b2c21552a62aa6dc5e1f',
 '_bmad/scripts/setup_check.py': '5e47a7255e7a478d335f0b41a130bf6adec2482f9f6662467ea478cb27530121'}
BMAD_CONFIG_TEMPLATE = ('[core]\n'
 'project_name = "WorkflowKitProject"\n'
 'output_folder = "{project-root}/_bmad-output"\n'
 '\n'
 '[modules.core-tools]\n'
 'design_system = ""\n'
 '\n'
 '[modules.method]\n'
 'repo_topology = "polyrepo"\n')
BMAD_FILES_MANIFEST_TEMPLATE = None
WIKI_CONFIG_FILES = {'.codex/config.toml': '[features]\n'
                       'hooks = true\n'
                       '\n'
                       '[wiki_guard]\n'
                       '# Installed repos use "wiki-only" by default or explicit "coexist" for normal\n'
                       '# coding sessions. Use "framework" only in this framework repository.\n'
                       'mode = "coexist"\n',
 '.codex/hooks.json': '{\n'
                      '  "hooks": {\n'
                      '    "SessionStart": [\n'
                      '      {\n'
                      '        "matcher": "startup|resume|clear|compact",\n'
                      '        "hooks": [\n'
                      '          {\n'
                      '            "type": "command",\n'
                      '            "command": "python \\"$(git rev-parse --show-toplevel 2>/dev/null || '
                      'pwd)/.agents/skills/codebase-wiki/scripts/hooks/wiki-session-init.py\\" --platform '
                      'codex",\n'
                      '            "commandWindows": "powershell.exe -NoProfile -NonInteractive -Command '
                      '\\"[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); '
                      '$OutputEncoding = [Console]::OutputEncoding; $wikiRoot = git rev-parse '
                      '--show-toplevel 2>$null; if (-not $wikiRoot) { $wikiRoot = (Get-Location).Path }; '
                      'python (Join-Path $wikiRoot '
                      "'.agents/skills/codebase-wiki/scripts/hooks/wiki-session-init.py') --platform "
                      'codex\\"",\n'
                      '            "timeout": 10,\n'
                      '            "statusMessage": "Loading wiki state"\n'
                      '          }\n'
                      '        ]\n'
                      '      }\n'
                      '    ],\n'
                      '    "PreToolUse": [\n'
                      '      {\n'
                      '        "matcher": '
                      '"^(apply_patch|Edit|Write|create|create_file|edit|editFiles|str_replace|str_replace_editor|multi_replace_string_in_file|replace_string_in_file|write)$",\n'
                      '        "hooks": [\n'
                      '          {\n'
                      '            "type": "command",\n'
                      '            "command": "python \\"$(git rev-parse --show-toplevel 2>/dev/null || '
                      'pwd)/.agents/skills/codebase-wiki/scripts/hooks/wiki-write-guard.py\\" --platform '
                      'codex",\n'
                      '            "commandWindows": "powershell.exe -NoProfile -NonInteractive -Command '
                      '\\"[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); '
                      '$OutputEncoding = [Console]::OutputEncoding; $wikiRoot = git rev-parse '
                      '--show-toplevel 2>$null; if (-not $wikiRoot) { $wikiRoot = (Get-Location).Path }; '
                      'python (Join-Path $wikiRoot '
                      "'.agents/skills/codebase-wiki/scripts/hooks/wiki-write-guard.py') --platform "
                      'codex\\"",\n'
                      '            "timeout": 10,\n'
                      '            "statusMessage": "Checking wiki write boundary"\n'
                      '          }\n'
                      '        ]\n'
                      '      }\n'
                      '    ],\n'
                      '    "PostToolUse": [\n'
                      '      {\n'
                      '        "matcher": '
                      '"^(apply_patch|Edit|Write|create|create_file|edit|editFiles|str_replace|str_replace_editor|multi_replace_string_in_file|replace_string_in_file|write)$",\n'
                      '        "hooks": [\n'
                      '          {\n'
                      '            "type": "command",\n'
                      '            "command": "python \\"$(git rev-parse --show-toplevel 2>/dev/null || '
                      'pwd)/.agents/skills/codebase-wiki/scripts/hooks/wiki-log-reminder.py\\" --platform '
                      'codex",\n'
                      '            "commandWindows": "powershell.exe -NoProfile -NonInteractive -Command '
                      '\\"[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); '
                      '$OutputEncoding = [Console]::OutputEncoding; $wikiRoot = git rev-parse '
                      '--show-toplevel 2>$null; if (-not $wikiRoot) { $wikiRoot = (Get-Location).Path }; '
                      'python (Join-Path $wikiRoot '
                      "'.agents/skills/codebase-wiki/scripts/hooks/wiki-log-reminder.py') --platform "
                      'codex\\"",\n'
                      '            "timeout": 10,\n'
                      '            "statusMessage": "Checking wiki log reminder"\n'
                      '          }\n'
                      '        ]\n'
                      '      }\n'
                      '    ]\n'
                      '  }\n'
                      '}\n'}


PROFILE_MANIFESTS = {'group': {'agentBlockSha256': '38d84b06fec51350af88bd3490aaee0bcbe83f23d644d0b0efede772cc3f9ec9',
           'bmadFiles': {'_bmad/_licenses/LICENSE': 'e24aa0eac38f8ccfe4a27854741efa48825c5c52518edb5ab7b2730b5fb24f6f',
                         '_bmad/_licenses/TRADEMARK.md': 'a0faa2e51f1e3434731239dbaf447a8a67d02c21d70e393d05fd8d35a8cb0648',
                         '_bmad/_workflowkit_wheels/jinja2-3.1.6-py3-none-any.whl': '85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67',
                         '_bmad/_workflowkit_wheels/markupsafe-3.0.3-py3-none-any.whl': '3216189a34a734835937300bb1ed0c7f0da925cc32c1dc8c1398001c9caf177a',
                         '_bmad/_workflowkit_wheels/pyyaml-6.0.5-py3-none-any.whl': '457b3ea3d6a57cf9db436c2cbac1a5aabd40d21e8cf4cee795638bdda0a17c04',
                         '_bmad/config.toml': '5b1ba8bcb71725d4f2e4c5331f39502bfa944e4e2f0c9f34b194685c7ea29d9b',
                         '_bmad/custom/.gitignore': '973b03a33f142c22cf9b65be285bebadd85790b6b55be04637d2f8c716f58fab',
                         '_bmad/method/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                         '_bmad/method/scripts/spec_lint.py': '633778fdd3901320573633e203beaae7ea19708c471a0095428b204782dd0b08',
                         '_bmad/method/scripts/tickets.py': '5d29d13c9f117a7fc1da0473f73083d8090820a4797122f41f93c7d9791b4e27',
                         '_bmad/render/.gitignore': '240a3e0d37d2e86b614063f5347eb02d4f99ca6c254de6b82871ff8d95532a7d',
                         '_bmad/scripts/bmod_utils.py': 'dc9d53277fa3ad48626a75b3ce47eed67384d0c127da1fed0ff235187cd7ea0e',
                         '_bmad/scripts/config_utils.py': 'b49145a92b17429db6f849d3570fcb4e916b781b076cd68671ca46f577e292bb',
                         '_bmad/scripts/detect_env.py': '13fe4dc3aaaaa6559b67dc1a7796e18ed6e622abe2a98dd66347a2c882eb7edf',
                         '_bmad/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                         '_bmad/scripts/knowledge.py': '5f727246a9d01e3c00318c94d37f013455b9be6af88635435007aad7c84e37df',
                         '_bmad/scripts/list_templates.py': '5ad9164ed396fc8382a67ea3f86ea5d7737db5cfcd86a3dfe73692441899ff84',
                         '_bmad/scripts/render_skill.py': 'e9f598afb5284f217d3f4a69927d14f41e9f61235a6fffdfe28661e66adf0988',
                         '_bmad/scripts/resolve_config.py': '52ddd2699d2777f3250bafddcb8eb1979b64ca2b23e908ccfe7fda31e5ca682f',
                         '_bmad/scripts/resolve_customization.py': '272a16082e13e69fb63e78895c5459a7e0a5244809af8092cbf4a76000567a73',
                         '_bmad/scripts/roster.py': '1694c771f564b248e2e7d981b53509f68529598f4bb0b2c21552a62aa6dc5e1f',
                         '_bmad/scripts/setup_check.py': '5e47a7255e7a478d335f0b41a130bf6adec2482f9f6662467ea478cb27530121'},
           'capabilities': ['adr',
                            'archaeology',
                            'audit',
                            'bmad-entrypoints',
                            'bmad-workflow',
                            'functional-exploration',
                            'ingest',
                            'lint',
                            'merge-repo',
                            'query',
                            'release-review',
                            'security-review',
                            'synthesis',
                            'visualize'],
           'files': {'.agents/gitlab-workspace-kit/group-instructions.md': 'a0d87d69442db3fa64918792fbc9f6672a988c86e03e929eedbd8c7612cd43ee',
                     '.agents/gitlab-workspace-kit/legacy-cleanup.md': 'ab8ff42786a77c18dc0d530225f19d8c16a1f900f77b72b867595fcc1d75ac28',
                     '.agents/gitlab-workspace-kit/profile.md': '7d8ce36e5c57191f266a3a35794e8360939472405e147bad5b837e9470f08722',
                     '.agents/gitlab-workspace-kit/references/bmad-entrypoints.json': 'da97342a19cd2cbd01b02dc6c653d6d8c8441fb1534835c08e6cb123d4863d0c',
                     '.agents/gitlab-workspace-kit/references/bmad-execution.md': 'ea07f47bcefc8fbf20b0076c4c6dc627281fd7501a64184cb26c25a23cf4aabe',
                     '.agents/gitlab-workspace-kit/references/review-launch.md': '1d41e6e4678a3fc10598d35c65e45f8cb7891716b03b4c1cc22cdf2a154823c3',
                     '.agents/gitlab-workspace-kit/references/reviewer-execution.md': '1dffbd31a1f4fb75eb90cf81ba0b846960e1ec5bed0224a7d1761002e3e95593',
                     '.agents/gitlab-workspace-kit/references/workflow-group.md': '7581d754a8e6735716c48ec13ab61c4068ce81d56ee9b3a7d508457d2093aab0',
                     '.agents/gitlab-workspace-kit/references/workflow-repository.md': '2a73d1487c3efbb78487d5874465361eabfe592dfb81430a45f9d00d24b15d80',
                     '.agents/gitlab-workspace-kit/review_launch.py': '7fa04df2a94c0ba474e3a3c270b190188dd383687b92480c25479dc4e674b51b',
                     '.agents/gitlab-workspace-kit/run.py': '90e479f198f331cb007c96701656e188dc9f8a25a1bfaea73f5fc7bc4ba154c7',
                     '.agents/gitlab-workspace-kit/runner-capabilities.json': 'ac948e93316136a9d0cca4ed1212d76d166278ed5816234977cebf05da7da27d',
                     '.agents/skills/bmad-advanced-elicitation/SKILL.md': '0d584d6933ec65f8984fb4abb9671c3afae0d4004dbfd0f0f2f93a8eb054e9b7',
                     '.agents/skills/bmad-advanced-elicitation/assets/methods.csv': '632153f1c7193c7bbb2d2d89325e96d2be68d15ed29ad663c85e9b03c673d1fc',
                     '.agents/skills/bmad-advanced-elicitation/bmod.toml': 'af7b23286bfb0664db9f856caad7da95236b0873e98430380434e907d166ec15',
                     '.agents/skills/bmad-advanced-elicitation/customize.toml': 'bf8f2b469335fd7d376d61cca80b973ad8605880b61910852a90640de3e687e8',
                     '.agents/skills/bmad-advanced-elicitation/help/advanced-elicitation.md': 'e4c60e9b38245a5359329f2373240df42d23d5444c2966ecb831dc49ba58ee39',
                     '.agents/skills/bmad-advanced-elicitation/scripts/pick_methods.py': '2a74cc3e72059b94789e2aacb5c04db332e12caf6920d817e041312ea3be2062',
                     '.agents/skills/bmad-agent-analyst/SKILL.md': '89bc01b877057876b20522db2240865e4c3dcdc66f81b101ddaec27eccf50164',
                     '.agents/skills/bmad-agent-analyst/bmod.toml': '7bf45d71b9469e85920213e8ccc65d18d2b27c1fdf1870c57d49b8e65af682d8',
                     '.agents/skills/bmad-agent-analyst/customize.toml': '48d983396e77a47aa5e9aa2b85e6aa41a45b3d9c5a21849cf9e96d5da4a5a48c',
                     '.agents/skills/bmad-agent-architect/SKILL.md': 'cc9555ae77df7526ff286e4bbc4bf9199bfbdeb421b2f38a7f336635c1905623',
                     '.agents/skills/bmad-agent-architect/bmod.toml': '8e752582aea053d81ae42e3591d450bb90496dac5f0f903fe21797dbbf301940',
                     '.agents/skills/bmad-agent-architect/customize.toml': 'e411328c58d6e21bb4536bfcc002634c1962bc0845088b5e97fd575358c5f55b',
                     '.agents/skills/bmad-agent-architect/help/architect.md': '6a8b54dffeb8fac300b29c7e8f71736c41cf680c5a8e1772c9a54ece6fc4226a',
                     '.agents/skills/bmad-agent-dev/SKILL.md': 'e7fadeaa37852880b89f1f193452eabeab60ac2b61d669d7b1f970509f752002',
                     '.agents/skills/bmad-agent-dev/bmod.toml': '88dedc4ee90b88348dfceffde8cec6ae19dce16a486dfb172e92672c2a5de79e',
                     '.agents/skills/bmad-agent-dev/customize.toml': 'a4ce77d837318df5be6bd17210af5c394ed5bb51bdf8e70923064051864cd66b',
                     '.agents/skills/bmad-agent-dev/references/build.md': 'c35ef3d50c6ec9d2a0ca359c48f23f550638a4487f992fac3cedf7009bb8b03c',
                     '.agents/skills/bmad-agent-dev/references/review.md': '5f79cf18a850e18a1eeedd63e1dc0dafdc8a59fa563474a8c04cf32b5accb63a',
                     '.agents/skills/bmad-agent-dev/references/unattended.md': 'fa0446d79061ca15de345298326f744922e5e40f3da888a8c2298f4a873cc4c0',
                     '.agents/skills/bmad-agent-dev/references/walkthrough.md': '3a4107fb88df45eafc8a5edcd344bf440e94559679e100b84d40f4f1ac5bdf78',
                     '.agents/skills/bmad-agent-dev/workflow.md': '718b132142ac09a86fc9f11ce3bb42390167bf5a55e9498141e91f225896afca',
                     '.agents/skills/bmad-agent-pm/SKILL.md': '15a55fc47385c8811a73e38a0ef86c69d2de3d1c861049d05eedd11ba2937819',
                     '.agents/skills/bmad-agent-pm/bmod.toml': '4a3f684f2dd2fef934387f49271909517083c70afa50013b0e10e3bd090c886d',
                     '.agents/skills/bmad-agent-pm/customize.toml': '6949206ec9bc45018a1e91b7e7d481628f1f2fbf3091209e2e2a83ea0d2ba66f',
                     '.agents/skills/bmad-agent-pm/help/pm.md': '161d154ea6cd37b036367f421e0c44f0b6abde8b712a941e2220602eaedf8f67',
                     '.agents/skills/bmad-agent-po/SKILL.md': '187f9606aa7b6443b6842edb73c5eab0284418ac94d7256761ec7804553b4c4b',
                     '.agents/skills/bmad-agent-po/assets/bug-template.md': '9777d480569ceb99422c5d17e33c70e688d26a0001c1f5bd834a277f874ae6bf',
                     '.agents/skills/bmad-agent-po/assets/epic-template.md': 'be99520b35455f3778729671217a95e1b5b494f853c051d6b5a561ea8ae29c08',
                     '.agents/skills/bmad-agent-po/assets/initiative-template.md': '2aa7f27a732232843b01e0f7bc4a13fed8f63ab3162f178c86e20032c6124f4c',
                     '.agents/skills/bmad-agent-po/assets/spike-template.md': '82d7aad820d6d5c2bf20177305db656ae24b3151adb70363de77d4cdba4fc494',
                     '.agents/skills/bmad-agent-po/assets/story-template.md': 'fa676273b8585acda151fbd6597ca3091230db1531b7b1ebe8a249a425e9e285',
                     '.agents/skills/bmad-agent-po/assets/ticket-template.md': '85e82fe08775ada71893b60c754e5461992b6bbdaa1db48b77cbf4df28f269c7',
                     '.agents/skills/bmad-agent-po/assets/tickets-template.toml': 'f3a99ba797e9c498a92999704edd182e65e7df16bbafaff4e8f24a614976e6c3',
                     '.agents/skills/bmad-agent-po/bmod.toml': '30ad6fa56fef7f73badf7d466e6b085b3f99ad64d3a44dab73111152ecd26d64',
                     '.agents/skills/bmad-agent-po/config/github-ticketing.toml': '09d2ee6793686544652786de54d9540675f5df75aeeaed51d748831d5fc70428',
                     '.agents/skills/bmad-agent-po/config/jira-ticketing.toml': '1c35064a74e62a11586f6a892b7416abafc37d2bd9f519302c7cc68d9979367c',
                     '.agents/skills/bmad-agent-po/config/linear-ticketing.toml': '972f6ed9210ca6b16f554fd3559e65ee4219cffc2545edb86926bcbf5b47fd65',
                     '.agents/skills/bmad-agent-po/config/notion-ticketing.toml': '43673bfaf82835c5faa555e9170f532b704ef960de78d5ca3161ea9a7e40b154',
                     '.agents/skills/bmad-agent-po/config/repo-ticketing.toml': '967aa1ebc7276c32d45a947e05b1529d3039e32ccbe360a221265a5295f4fc76',
                     '.agents/skills/bmad-agent-po/config/trello-ticketing.toml': '30768cb53bcc511d6dde7cb16efc0c1d455b13651bc659f870b047403f981f49',
                     '.agents/skills/bmad-agent-po/customize.toml': '8af9d7302365d9a71e2ff29abab2751f6ef85e540f401a4da9f254f3be5741a0',
                     '.agents/skills/bmad-agent-po/references/board.md': 'b62db0e0c40ba70d3aef5d5d1fe7a03e725c9d5d9f4c78a3798a8edc386bc54a',
                     '.agents/skills/bmad-agent-po/references/replan.md': 'ff1b2e4c6f7920345d0789a0605d379dadd0bf3ae74b03f4b27056d1aa48da55',
                     '.agents/skills/bmad-agent-po/references/slice.md': '4f5113d9b78955829464d86ba217546ca44c1f00bbf2b1a59c8abf9233e154b4',
                     '.agents/skills/bmad-agent-po/references/spec.md': '0342ca8148976b047443423aa3f7ff308cf928572288f5114ba19319e080aeda',
                     '.agents/skills/bmad-agent-po/references/store-setup.md': 'dd80c510dd9cbed6f50002b61bf71f2c1165823533860749dbbd6b75fb445890',
                     '.agents/skills/bmad-agent-po/references/ticket.md': 'd535f4ebde32970ee0b038b1e949fc83458f52c4affdf2fb7627bde4e366c27d',
                     '.agents/skills/bmad-agent-po/references/validate-checks.md': 'ce6ec33dde5be465c9ee2374d688d5ff4b39cf53beb61a24486130581066714b',
                     '.agents/skills/bmad-agent-po/references/validate.md': '6572ef07889d25351a3e8c97fbc66af4d8171b4e7ca710a02a2326ffd2efc5a6',
                     '.agents/skills/bmad-agent-po/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                     '.agents/skills/bmad-agent-po/scripts/memlog.py': '6b3e0f485f72fafea2c0ed06b290a191b0a4aac748889ee2b4fd185410ff5f47',
                     '.agents/skills/bmad-agent-po/scripts/read_store.py': '2312febcff3f5e1b1148484783b16e68917ac6f48a219ad3170e14d1cf61be58',
                     '.agents/skills/bmad-agent-po/workflow.md': '11a26318947873b1fc630cbf0f59032b49c4508786963baa744c5e6074320c70',
                     '.agents/skills/bmad-agent-ux-designer/SKILL.md': '13c47cd222881a05fa8be21593ca95f561ef78270e09140df05f497eb7f2ba4a',
                     '.agents/skills/bmad-agent-ux-designer/assets/color-themes.md': '1b8f80673f24e2c373fb2863c798429318487d406004e6457e25e4d9b636eca2',
                     '.agents/skills/bmad-agent-ux-designer/assets/design-directions.md': '812f5b4198d8b146aaa98c8c3df6814875e7ecd641e8b4faa054d9da89f44914',
                     '.agents/skills/bmad-agent-ux-designer/assets/design-example-editorial.md': 'ed10853ff4e43d044423fbaf5b24741db714354c3b314a5e0dc7163d556d4ff3',
                     '.agents/skills/bmad-agent-ux-designer/assets/design-example-mobile.md': 'bae5ddfe11c4b55c3134cbd567d4fc810fea389475eb3605fedd96124fe33b13',
                     '.agents/skills/bmad-agent-ux-designer/assets/design-example-shadcn.md': 'ba189df9538b87b6fc7023be22e734c86ba97178de52e2b37a9527a9c82ebfcc',
                     '.agents/skills/bmad-agent-ux-designer/assets/excalidraw-wireframe.md': 'e59663e39d4ece59ef1009ed332889be535317f5ea2f51b382747f61cdba4ca0',
                     '.agents/skills/bmad-agent-ux-designer/assets/experience-example-mobile.md': 'bb982b1d1a14b13e72fb50d3029217a520f7f5414d1dd5fabe839614f3dcc474',
                     '.agents/skills/bmad-agent-ux-designer/assets/experience-example-shadcn.md': '5db6325799c098b99f418009053641efe253ed0925992ea2b1f33dd5f14f99f6',
                     '.agents/skills/bmad-agent-ux-designer/assets/key-screens.md': 'ac279ad18588911f60d8bff281e07effc1f59ea21ac97befce95d6466fe24c84',
                     '.agents/skills/bmad-agent-ux-designer/bmod.toml': 'cd0d1c51e5a56c8267b930223fb30ec95b95e755b2fa325b401d8986856ba1a3',
                     '.agents/skills/bmad-agent-ux-designer/customize.toml': 'c0994f45149c9bf9540db1a35cf8fe341e7094be5d283f1fe8b2bfd564bee835',
                     '.agents/skills/bmad-agent-ux-designer/help/ux-designer.md': '695342a58540ace1afad6d1ef0ae4b2810c14f01ea4cb656e65168c932826518',
                     '.agents/skills/bmad-agent-ux-designer/references/creative-tools.md': '2835c1f628d691bd00510b077565441302981dc6b40139030bd112d090f310ec',
                     '.agents/skills/bmad-agent-ux-designer/references/design-md-spec.md': '3d6d640fea03e05c47e57da211d982b25545b03f16ebe559892d274a3365d683',
                     '.agents/skills/bmad-agent-ux-designer/references/external-design-tools.md': '76292ed514ad1109fd629519aa011cbea5e77cf497b1af795981fcf836947a0d',
                     '.agents/skills/bmad-brainstorming/SKILL.md': 'f9dc4aad323a9c67b0cd46b9813a152e7e1e671cf8d82f7b6ba11ae45a6a7369',
                     '.agents/skills/bmad-brainstorming/assets/brain-icons.json': '8db86ceac6b7056f2bccd896e96b90118bafc6a2ff4b65f1f924bf7a880c056a',
                     '.agents/skills/bmad-brainstorming/assets/brain-methods.csv': 'fff112eabca1a9cb8b190f8314bc47678becc5782a2372e11c83daa0e33b6dfd',
                     '.agents/skills/bmad-brainstorming/assets/brain-selector.html': 'c8bb63bb645d6235ade3e56d0e929654e06ab63e53df91b8092ff602d8ea25e3',
                     '.agents/skills/bmad-brainstorming/bmod.toml': 'd8f72e3cdb91553bfde99d48073ccd1ddac2ca4c380b4c19daf7e2c96fdbf1bc',
                     '.agents/skills/bmad-brainstorming/customize.toml': 'd931397226f99304ebece8a02b5f5bcea0e98f2be9be1ed4d675f38a6e007368',
                     '.agents/skills/bmad-brainstorming/references/converge.md': '9316e20f2aceea9e56a86fbc7b2178048a036deacbd25aeba664e99e30aca897',
                     '.agents/skills/bmad-brainstorming/references/finalize.md': 'f463a9022bded9a99bc5bf7a6a07a61d349c2b4c3e635db2e726d7b66bfc0897',
                     '.agents/skills/bmad-brainstorming/references/headless.md': 'd649e210db8c7a0bdbd42735b947bc5059c50bfed42dfc5b51abcc6210711ac2',
                     '.agents/skills/bmad-brainstorming/references/in-chat-techniques.md': '540485fe300024e22e36dc08b1b71b6116ead28c31b79dc38d2552a18e23757e',
                     '.agents/skills/bmad-brainstorming/references/mode-autonomous.md': '80ec2843e6c2090f65994af2c36c59df6d15ca12a34377e7e27d9b1c9fe48039',
                     '.agents/skills/bmad-brainstorming/references/mode-facilitator.md': 'c18b0ce5a5a3865ff10083d900c1670cb03e6a2303afd0bdd59b66a2c349202a',
                     '.agents/skills/bmad-brainstorming/references/mode-partner.md': '08fa5aa0efb5dd65a5b72aa8800dcc77f52e00e3abb96b6c81355b02e8303b45',
                     '.agents/skills/bmad-brainstorming/references/resume.md': '74911c10e185f165c4839bfb7da123d83b62e4aacac753d0ad305d3dc110ff9d',
                     '.agents/skills/bmad-brainstorming/scripts/brain.py': 'bca80f0ba49f7fff1de17d3ffea9bc4784fa9a778c2e2bdffbbe233218bef066',
                     '.agents/skills/bmad-brainstorming/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                     '.agents/skills/bmad-brainstorming/scripts/ideas.py': '2ed00926c8e47be2eb76ea39f211a5d6507a433a2d66f18540a39a04875b213c',
                     '.agents/skills/bmad-build-auto/SKILL.md': 'cab3cc8a54e8cc55e4d012f1e4198dfeef78c18eae8455bf9d6e34a6969d63d6',
                     '.agents/skills/bmad-build-auto/bmod.toml': '2b096c39da10f6f0abb2e898990cb3e9f7eaf6abf867fa8588da309ae2cae65c',
                     '.agents/skills/bmad-build-auto/customize.toml': '315bdd8b9e9b87f0a5564e641a969f6a24be8cd2f49b8a3da8c8c6b45836b94c',
                     '.agents/skills/bmad-build-auto/help/unattended-builds.md': 'f0e28b3e56d991984befed01343445146207c95cd29764f410f1c2d6214aaace',
                     '.agents/skills/bmad-build-auto/plan-template.md': '6e0c355843a9ff163040328e7aaf816ae8fb6e9e1590dbce1db13597012062ac',
                     '.agents/skills/bmad-build-auto/references/claims-check.md': '25fb9420cad1d453d12d2a6d7eb97142fed97204513a1a9cab4ca36756e2d67d',
                     '.agents/skills/bmad-build-auto/references/deletion-check.md': '2690305265a71a83c46f3f35f2c972552d440447d9fc3e5ac20b5f728cd7749b',
                     '.agents/skills/bmad-build-auto/review-prompts/edge-case-hunter.md': '139eb942f8dde0c6cc3d9e5b6e1674596ac5deec45e698ea567e58fcd00c0dcc',
                     '.agents/skills/bmad-build-auto/review-prompts/verification-gap.md': 'a638221f32731a60670c56cf95488062eb222c298826dd54a0fefd081e87a96f',
                     '.agents/skills/bmad-build-auto/step-01-clarify-and-route.md': '3e49b0aad565c04531c18eb4a20a49316f5c930d7ed42f8a9a32a2d2dba45556',
                     '.agents/skills/bmad-build-auto/step-02-plan.md': 'cf3510f4e8c3b01b9d8a511d77fe39769db6e9163f7baf93b161fcc9eb3cee56',
                     '.agents/skills/bmad-build-auto/step-03-implement.md': '2017bc86c395fd044554e68cd50bf237a24d99b71d8098a5647697046b140deb',
                     '.agents/skills/bmad-build-auto/step-04-review.md': '4b3ac9a65d042152b183c04ce0521d78691d7255b8bc7c8cbdc3a8ced2994a71',
                     '.agents/skills/bmad-build-auto/workflow.md': '6d958740af03bb95f5d88f41d33850e4b280d4b73ccebbfd444a91dd2b556763',
                     '.agents/skills/bmad-build/SKILL.md': 'c0b221c93536e1ba45de134e60a794db0ca7db138a2a26a020fc570f32de7df3',
                     '.agents/skills/bmad-build/bmod.toml': '3dde9f5acc3c20dbf080d3832cd3a14491221fb8287c5558a67f74d9f29d2096',
                     '.agents/skills/bmad-build/customize.toml': '824ea02c3582b2298bcd76debf271438a25b302e63731d907f320ea15bd22825',
                     '.agents/skills/bmad-build/plan-template.md': '50dfa171ca862b2b5a24b4bae721dcee60a168791c713fac8d3236dda49a07fb',
                     '.agents/skills/bmad-build/references/claims-check.md': '25fb9420cad1d453d12d2a6d7eb97142fed97204513a1a9cab4ca36756e2d67d',
                     '.agents/skills/bmad-build/references/deletion-check.md': '2690305265a71a83c46f3f35f2c972552d440447d9fc3e5ac20b5f728cd7749b',
                     '.agents/skills/bmad-build/review-prompts/edge-case-hunter.md': '139eb942f8dde0c6cc3d9e5b6e1674596ac5deec45e698ea567e58fcd00c0dcc',
                     '.agents/skills/bmad-build/review-prompts/verification-gap.md': 'a638221f32731a60670c56cf95488062eb222c298826dd54a0fefd081e87a96f',
                     '.agents/skills/bmad-build/step-01-clarify-and-route.md': '076f2f6d5b286d4aa1cc00d3fc3c0991ad23761c2da12b5af7fb44c1bad25ad8',
                     '.agents/skills/bmad-build/step-02-plan.md': 'a4ef65ea13668462927703000e5786c3ff606ed08865f7bd2bb31c83e06ead92',
                     '.agents/skills/bmad-build/step-03-implement.md': 'e492fa9df4ee93b777d51bb621699d4fa8e34b9b17ac989459c59d65e7388a22',
                     '.agents/skills/bmad-build/step-04-review.md': '1b152f3f957a964f9965b33327afdfba19bc1994ed65ebbd1ffb032dfbf3453b',
                     '.agents/skills/bmad-build/step-05-present.md': '7880f7203794ffae4ad703ba6110a3347c20d31e1f47f0da188770e2c4738a27',
                     '.agents/skills/bmad-build/step-oneshot.md': 'e5224b59395175bb6219f8555e85ea01f6417ce3597bf2284f916ac27914a205',
                     '.agents/skills/bmad-build/workflow.md': 'dc1fa43c4d3353fd6f3c237f56b95301f916bacc801e01b87d049e8c3831d852',
                     '.agents/skills/bmad-code-review/SKILL.md': '23bd02f03743ad81da5326fece346b371580abf8114e9c5f377d226b8ffde1bd',
                     '.agents/skills/bmad-code-review/bmod.toml': 'f5891d406876e4dd9681408f7d304f8d75e739a0fee646ef9cafdf862b73e71f',
                     '.agents/skills/bmad-code-review/customize.toml': '075bad274929383c18034d7f6c6713e6ad61b7284d03cb98e1c8cf8f6b82f727',
                     '.agents/skills/bmad-code-review/references/claims-check.md': 'e7a26d72f810d7cc9796047574632f1a51d83118e2b112004e9fc8907145ff83',
                     '.agents/skills/bmad-code-review/references/deletion-check.md': '2690305265a71a83c46f3f35f2c972552d440447d9fc3e5ac20b5f728cd7749b',
                     '.agents/skills/bmad-code-review/review-prompts/edge-case-hunter.md': '18b23f2c4f7adc537f43156d8a03c002f86113d3f95c4a5d3dbbfa7e6766ff50',
                     '.agents/skills/bmad-code-review/review-prompts/verification-gap.md': 'a638221f32731a60670c56cf95488062eb222c298826dd54a0fefd081e87a96f',
                     '.agents/skills/bmad-code-review/step-01-gather-context.md': '9af810073f7a969eeda593dabf353986805636d5340acb5844331fd315ad3eaa',
                     '.agents/skills/bmad-code-review/step-02-review.md': '78a3faf2ec9daea7e1c268bedd95436595496ff0dc63bf9968d059deab98dc3c',
                     '.agents/skills/bmad-code-review/step-03-triage.md': 'b89c1a1a7f2a445a556d05a73e939625638dfbdae98f6ab72038fabf81998171',
                     '.agents/skills/bmad-code-review/step-04-route.md': '58d348763fb29edd83a34f55b02a378e9a14873f897ee85373f8c1c4f9ec8ebd',
                     '.agents/skills/bmad-code-review/step-05-present.md': '1879e10653e5a4d20af0152d3d2ec4dfffd4454571be897d2f19e6eb520de165',
                     '.agents/skills/bmad-code-review/workflow.md': '837472401b7354b26eb5506121e2823322ff62b08416529259432208e796b760',
                     '.agents/skills/bmad-customize/SKILL.md': '240d536d5f84f9be628ebb36b7b3e23ae03603d9da0d5cbc3c4658509fac6c43',
                     '.agents/skills/bmad-customize/bmod.toml': '24f44ff34f66846897e45591d1fbfb34e3aa6dbf4196aa4ea978c7e241dedc58',
                     '.agents/skills/bmad-customize/help/customization.md': '150970a6195a76e5e7c262991df5525676d6000922632857502cb42200110c86',
                     '.agents/skills/bmad-customize/references/central-and-rules.md': 'a6732ea16f64ebca511475e687974c7d5f07fbce5de48483d7b139ce54d5702f',
                     '.agents/skills/bmad-customize/references/document-templates.md': 'cb93631b5d1172be9e30f3af982649f309f1b32a5686702329a09d983665ba66',
                     '.agents/skills/bmad-customize/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                     '.agents/skills/bmad-customize/scripts/list_customizable_skills.py': '991a2b169c4e47bf6bf084a02021b14d31ef77d7c99c86146c6194dd388e4814',
                     '.agents/skills/bmad-deep-recon/SKILL.md': 'd617c7f2d85b0cb0d5bb41deba5f2e894459ec2718f4cf009c842962be1ee2bb',
                     '.agents/skills/bmad-deep-recon/assets/codebase.template.md': 'b731cfc0e2d70c32b5686e7cab3322cc820de4c37884e65ac3aba20f9709c433',
                     '.agents/skills/bmad-deep-recon/assets/research.template.md': 'e70f1881dd4e0f8606c74180ef824142b7c98f94c0581f9ce925772a529c2aa8',
                     '.agents/skills/bmad-deep-recon/bmod.toml': 'ada4064af32314f9520b9b8b61c9fbd9a6a09982f5d7c566e209ff092673645d',
                     '.agents/skills/bmad-deep-recon/customize.toml': '8c8020b41c6d230e639148d1bd55a8554f8abc96f7ceb77cb4595d4620821c87',
                     '.agents/skills/bmad-deep-recon/help/research.md': '236e8dd98cc7dda6a78d7910b5be7fa06febde563d6180f3365bc0c05d247d34',
                     '.agents/skills/bmad-deep-recon/references/codebase-analyzer.md': '8bffe26e92ea22eb9ce615f97ac2059fde6d92e7053c66f2ab7592ec42d6ab9b',
                     '.agents/skills/bmad-deep-recon/references/codebase-historian.md': 'd7bb7b94d88353b6e9a3e7e48b7684fb4d8925cd80100fdbaa2a9cdc9a3b6493',
                     '.agents/skills/bmad-deep-recon/references/codebase-locator.md': 'd13f460af2bac97e5142aedcd3fd0e39b1e52e20ffe5b01df1e60407ffc5c66b',
                     '.agents/skills/bmad-deep-recon/references/codebase-verifier.md': '67b9b8aac2132c9ee9a6c744d7dc77acdb5df844dc7a2026b22926d87920a94e',
                     '.agents/skills/bmad-deep-recon/references/codebase.md': '9d3f07da083eec5b54a4356c9974007dbfef68b1552b8dcd28e2bb7f70a5db83',
                     '.agents/skills/bmad-deep-recon/references/draft.md': 'fef2f65ae96cfa0fbb735dc663adebf2f1193a8080059c47c75d00d6888fb2bd',
                     '.agents/skills/bmad-deep-recon/references/finalize.md': 'd29584a8efe4031bba6a5db4494f9682f07c0712d1101d796f2213d180a70ad0',
                     '.agents/skills/bmad-deep-recon/references/html-briefing.md': '3b2aed1f29d725d40f65c0231faafc70ba576e17acb10df0ccfd95952a63af65',
                     '.agents/skills/bmad-deep-recon/references/lifecycle.md': 'd3ddfdc1d4a0270e5a85d85c7b0466fd19ef72c4867169b0415a5e70357c4065',
                     '.agents/skills/bmad-deep-recon/references/process.md': '43775d2a11f7380bbae401b9853d84144aaf2bfc7f437835fe38f9081a1f0ae2',
                     '.agents/skills/bmad-deep-recon/references/run.md': '88d5c807a37d979cd469e668f8407f1db061443a1e3c31a8f93d3385bb1cfe44',
                     '.agents/skills/bmad-deep-recon/references/selection.md': 'da7fbd157e11e86eff3363639feaabfe3e4257e5381e8a4464df848ec9a95ae0',
                     '.agents/skills/bmad-deep-recon/references/synthesis.md': '5ff19f5b5e8555b736c62fae9ab71b8735480bfab9fdd2ff1bac21f0170cd5e4',
                     '.agents/skills/bmad-deep-recon/references/verification.md': '08559d3b917326ef35e5c97b9e4fc0ea1bfa4ec2f2f4e1c79e8dda0b26721929',
                     '.agents/skills/bmad-deep-recon/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                     '.agents/skills/bmad-deep-recon/scripts/recon_kit.py': 'de3b2a1923e85dea0e49fed22c1f5255a17870c1ba0b49cf257a9a41fcd6f329',
                     '.agents/skills/bmad-deep-recon/types/academic-lit.md': '50a9b43b76eeb3ebc61b8586840227294723f605b0ee3f705b7d520228144834',
                     '.agents/skills/bmad-deep-recon/types/competitive.md': '519749aea0145ef47a6312d44957ee29c7945c2433a54db108d8af62419293a9',
                     '.agents/skills/bmad-deep-recon/types/domain.md': 'ffc3a8e2254a2f87d34dee5f5df65e3933a8ebe8923bd33ecf5a8b4dd358ae2f',
                     '.agents/skills/bmad-deep-recon/types/market.md': 'd19f819b4e31e5ec947656666e2af91f6d1ab34d30c0ec19594a7c2928c6bf1e',
                     '.agents/skills/bmad-deep-recon/types/technical.md': '75cc8040ef5d6dda816b734b024606e49a09805807c3c238f0e41bbdb71fb6e6',
                     '.agents/skills/bmad-deep-recon/types/user-voice.md': 'ecc64e97faa398d6b4a0baddb0b37c8734023d35a59f993ac0d80ab2143a6742',
                     '.agents/skills/bmad-facilitate/SKILL.md': 'e3ac6fadf1ce49a965b5dd2974557c0b5d389f25e8420748448e54df7ecde6f1',
                     '.agents/skills/bmad-facilitate/assets/rubric-document-template.md': '154ea092b283eb3779bfa90079e41f647d7a4ba56a909b1080cd19ac6fb2285d',
                     '.agents/skills/bmad-facilitate/assets/template-document-template.md': '4a895a5679fbfd69240c048ee3be0751a3cfeca6c75774c16ac689ce22de271b',
                     '.agents/skills/bmad-facilitate/bmod.toml': 'ebb8de2382d5a600cb09b68ed8aef524212970bc87d136fb07ad14239a2b9928',
                     '.agents/skills/bmad-facilitate/customize.toml': '69eff484fcf222e675f57d60369dc9b88fa4ce13aafc5c4484919e6596be404d',
                     '.agents/skills/bmad-facilitate/help/facilitate.md': 'b5b588d180613cc986144665081c701cd91d428361f41994d3b75825c5013ac9',
                     '.agents/skills/bmad-facilitate/references/finalize.md': 'b2863aad3692182b73a7dc939d86aa7f44f526f88c9d723180979fd48a602788',
                     '.agents/skills/bmad-facilitate/references/headless.md': '28b2c1ce9a672c725ef29ce490fbf1b6334f536c118794e9f9fbe8b97b8a6e8a',
                     '.agents/skills/bmad-facilitate/references/rubric-general.md': '6d62f83e7e9114af42fccb278115e7e8406569ebd4e4726ed4f53bc370dbcba6',
                     '.agents/skills/bmad-facilitate/references/update-validate.md': '7c1d1f17029845fd4312194ad7e32112034fe8a37961797aac07b94c4e11191a',
                     '.agents/skills/bmad-facilitate/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                     '.agents/skills/bmad-facilitate/scripts/progress.py': '98221a916cad48bcb4dea2e9d873040b8de4e34e07a03842dc9f02045b485bee',
                     '.agents/skills/bmad-forge-idea/SKILL.md': '707d0a1853dcaa0469f759c118a60e36bf9b6f2c265e7a37409cc28608f9ae5b',
                     '.agents/skills/bmad-forge-idea/bmod.toml': 'f68fe338aac647f989a5db8ee4d4ddc487846ffb482db38b2a4fe65e60a37710',
                     '.agents/skills/bmad-forge-idea/customize.toml': '622facc6c47fa6eaec537b15c304992605cb0f41b0dbb18645722131b805be56',
                     '.agents/skills/bmad-forge-idea/scripts/resolve_personas.py': '07e4ef124c0a63158090dee1ecd010e8e24fb158a5815749563dad19982cbebb',
                     '.agents/skills/bmad-ingest/SKILL.md': '38252e83a56b81210c203a42e6aceeddc5cf4776e08034dd3c8e4390a9168f7c',
                     '.agents/skills/bmad-ingest/bmod.toml': 'bbb5da8d86178b0c879927502eafabb6a04203e700afafcd3008c4f6df8277d1',
                     '.agents/skills/bmad-ingest/customize.toml': '8ec1b2b436b6246ca43a0aad8705265905fc36b60b4770487411be338b89f8ff',
                     '.agents/skills/bmad-ingest/help/ingest.md': '2c440880d7e9256b3c015b20f35a8835c3811e32edbcaceced21fb929033acd2',
                     '.agents/skills/bmad-party-mode/SKILL.md': 'b3744ad9a3aece716f8a15e186b65d516077aa8c74f77e3af3701e11cc3dc9cc',
                     '.agents/skills/bmad-party-mode/bmod.toml': '81f678fbaad85d2de56ed1a7acfabbf569dad86185089031e58a0475d18422ab',
                     '.agents/skills/bmad-party-mode/customize.toml': 'f9796691ce03d1108394da824fdacc6b148cf48fed2cdeaa2f9bc5f266df1ef5',
                     '.agents/skills/bmad-party-mode/help/party-mode.md': '0491d0637f6d23c94b4c79055cc04663cc560af34ebd1bd8021b2ba6f65675df',
                     '.agents/skills/bmad-party-mode/references/create-party.md': '8f4ae6f618bc885b8ef0c27e3b3e5e92001ea3a9742b1ce4f71f807ad2abe16d',
                     '.agents/skills/bmad-party-mode/references/mode-agent-team.md': '586f9489a7a9ae83e3dd4b7928afcd25195b07ab51364173504494ec1bd0063d',
                     '.agents/skills/bmad-party-mode/references/mode-subagent.md': '8d6b2fa61657f348898d51da51c74f92ce5eb38652edd5dc5a2ce67b34d1fb8a',
                     '.agents/skills/bmad-party-mode/references/party-memory.md': '02063394bfb3f1d8a7a43e77262d109b87eaa86530e6487e87db11f6871d0869',
                     '.agents/skills/bmad-party-mode/scripts/party_memory.py': '44679148e25fa47b072855ee1dbd1327b25f5862a55589a7798a0881d9f451fd',
                     '.agents/skills/bmad-party-mode/scripts/resolve_party.py': '46ec2ef67b63441d7c76e4e453f8b569ff4eac4751aef55622a910707a3cc10f',
                     '.agents/skills/bmad-project-context/SKILL.md': 'a1d426ccfdc6a589d511f16ebb95bcd0e85172cae86a8d6137cf0cd53dd18960',
                     '.agents/skills/bmad-project-context/bmod.toml': '67f1bcfce0b4db0341775e031d4b1a6ccbafc1cdc71e6fd2ec235cde2958d377',
                     '.agents/skills/bmad-project-context/customize.toml': 'e3f65326f45b189e72f5a3f4722aaf60655aeafe78a7aeabe5908d02348b8eec',
                     '.agents/skills/bmad-project-context/help/project-context.md': '0f9b72d57bfc41713482a8257fe6906ce954295b692f93c82d12ca38bdba1233',
                     '.agents/skills/bmad-project-context/references/best-practices.md': 'cc98e9a4f21a70e15c9170a2caa2e1d4da3be1c84ab7f827cd43df001e36b512',
                     '.agents/skills/bmad-project-context/references/template.md': 'e1554c4109f012ff3dcf92f72441bc831b4f0253bd7d77274946965952e731c3',
                     '.agents/skills/bmad-qa-generate-e2e-tests/SKILL.md': '7ffa87548242079270acf0ccdd978aafd2930e70bf7e23ede3720a4ed1334109',
                     '.agents/skills/bmad-qa-generate-e2e-tests/bmod.toml': '86579730403b2698a2ce2f9f9db94219df6004c2d8fbd992efc0cc2ed9d40112',
                     '.agents/skills/bmad-qa-generate-e2e-tests/customize.toml': '66b768b4f5bc6eee5b0fc54b5ffd17fbb2a95e70a9385c48eb76caa1456acb1e',
                     '.agents/skills/bmad-qa-generate-e2e-tests/workflow.md': 'f8e4306f9a8ee19a97ef5d501b970de334f87422f7046fc417cd633640200a8d',
                     '.agents/skills/bmad-retrospective/SKILL.md': '5ad3e706d1f243302cd809e78b9f440cea3e4e158b7fdf4a5af79ce1cc703ec2',
                     '.agents/skills/bmad-retrospective/bmod.toml': '72ddc659c8d5faa5f4cefbc002985f79b6ff4cebfbe918e6cdd1630885d2fb7d',
                     '.agents/skills/bmad-retrospective/customize.toml': 'fb04fb143dc57ccee0657346724f6af6d66e860aa3dafa22c0064f5a77ba04c2',
                     '.agents/skills/bmad-retrospective/references/acceptance-verdict.md': 'e0b2e8d93c7c163aa7d205109143fb66eede09f806b80ce938a238714ad720e9',
                     '.agents/skills/bmad-retrospective/references/aggregate-views.md': 'bd7d826b271f867d1dac7e3181495649735b57a7e542093ab6b744e61b82af58',
                     '.agents/skills/bmad-retrospective/references/evidence-gathering.md': '76747ffe5cc3408da055cb87a2006de14b6bb3c619c713176c4a5b6cac5c6882',
                     '.agents/skills/bmad-retrospective/references/retro-document.md': 'f16aaf5b164e4afd8fdbf42091d291711bdb50240e2a52007cd4953198510412',
                     '.agents/skills/bmad-retrospective/references/team-discussion.md': '9c744f4eca8774df39bf4a6a7b94573914ea458ad0decc01414ddaad49146cfa',
                     '.agents/skills/bmad-retrospective/scripts/git_evidence.py': 'b1c7ceb936ede23b9606bfee06aead8bf7185da8945e2ee192ece46d50121522',
                     '.agents/skills/bmad-retrospective/workflow.md': '397d0eb97c80599b380dae8e2e4d4253310b8eab8a3179ae4802764b2d3a0f77',
                     '.agents/skills/bmad-review/SKILL.md': '86db5554acf07ac4006de4f2b20bf0d563e9327b6494484ecdff7bfb974e74cd',
                     '.agents/skills/bmad-review/bmod.toml': '3fb25f721d22e7fb863b0ebf5a86e45549c0cf705c0eaf7d0c37f017f0144bc3',
                     '.agents/skills/bmad-review/customize.toml': 'd2b68d0d516ba614885963f5817d748d5b09eac9d2e8f0b08e56ecca2b8adaa9',
                     '.agents/skills/bmad-review/references/editorial-common.md': '59dd86b02df64b714c7d174f471a99a6986b217008e7577fa363f6c1440a84c9',
                     '.agents/skills/bmad-review/references/lens-adversarial.md': 'f04181ba5958d3b52acd49d0f762085e887e72722857346b192ff1f275a03a06',
                     '.agents/skills/bmad-review/references/lens-edge-case-hunter.md': '615135ca2c388cba8e546c006c1a19198471267f8a7cb9cad5eb7cc5d688c2a3',
                     '.agents/skills/bmad-review/references/lens-prose.md': '5d54b690479664f83cf322067fc850bc0a54c7ba75f92d302075044516b8ba36',
                     '.agents/skills/bmad-review/references/lens-structure.md': '5a6a0a2f53a1dfde909fa5965873f67baa30f79c6e63bf4216b4a61021734078',
                     '.agents/skills/bmad-review/references/lens-verification-gap.md': 'd8ee4cbb18b8f2aad012caa533f21ba2f3491f34381e9b21470b1e09874d012a',
                     '.agents/skills/bmad-review/references/structure-models.md': 'd2b1cdc902d13c21d9fc6670f272bbf4add0bc00346d599e87e7e2f435c3ddac',
                     '.agents/skills/bmad-shard-pro/SKILL.md': 'cfe98707092b4040c969002e8857d77d8c7146098f9840c07c6b0214af9af86d',
                     '.agents/skills/bmad-shard-pro/assets/sharded-note.md': 'b986f128c031b17f2f28620d128c137502f30c0fbefd5766147f9c0c49495420',
                     '.agents/skills/bmad-shard-pro/bmod.toml': '08f7f303e2af76da8a0e2b92c89ec51551204e3d660af0d2e30013c293725f8d',
                     '.agents/skills/bmad-shard-pro/help/shard-pro.md': '12e7cb873bd5bd79dd4129e69406f71f4494278283594cd7a1a6014e7735cd30',
                     '.agents/skills/bmad-shard-pro/references/update.md': '39a2b705569f4d79b93d599be84080e26cc4d57dc22f732b758631329e07422c',
                     '.agents/skills/bmad-shard-pro/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                     '.agents/skills/bmad-shard-pro/scripts/shard_tool.py': '5cf87f8f0150949ff4330372671bf229e2904fcc263a2ad3e41dc5bfb7ef51af',
                     '.agents/skills/bmad-walkthrough/SKILL.md': '15a002f975441bbd57ce6f6dd458729955ebb9c2bd603b74954919690557e1e2',
                     '.agents/skills/bmad-walkthrough/bmod.toml': '8a80e4bd73d51acf2724a56f248dfd097aea056e3a157aa0808540a74b02034e',
                     '.agents/skills/bmad-walkthrough/customize.toml': '303ed2eb857f07adcd59328916f5402cd32b0b39a201c90dd92090da1587ea9b',
                     '.agents/skills/bmad-walkthrough/step-01-orientation.md': 'dbc29d319e8981815a3515e6afa0dd12e72949996d75979b86d26bbebb5c111b',
                     '.agents/skills/bmad-walkthrough/step-02-narrative.md': 'ee601c9a034c48e18269678cda5aeee1d669bd878bba3ff820e5fbf762f5940d',
                     '.agents/skills/bmad-walkthrough/step-03-walkthrough.md': '81202306ae40b04944278355c59cb15ea077df0bd5f1848e2f95c450ef7232a1',
                     '.agents/skills/bmad-walkthrough/templates/log-template.md': 'd7b7aa7cbea9e02202b8c8fd5d7f0bed7223df1fd65bf1a2327ed39e784b02b0',
                     '.agents/skills/bmad-walkthrough/workflow.md': 'ce7ea4fdf6cb3bc4345518be62ea2f20ab2919552c57c4275c95d5178ec06e6f',
                     '.agents/skills/bmad/SKILL.md': '87e6fc3434193aa91c9a245ba8f41fded10bd540b3c7bf169478211effb69165',
                     '.agents/skills/bmad/assets/config.template.toml': '10118c70f2bdf724734fb67aa4c0db9127affa3e8f48c38452d9d7756d5676a3',
                     '.agents/skills/bmad/assets/model-catalog.toml': '5518c68145cc0ec0314495ad1e6ce2b0b15d344858ae1d25063474cabfaf824d',
                     '.agents/skills/bmad/assets/modules.toml': '6327b94e976d5f2e42e6827c9ce5e2e5204adb03a526b958355c42ac95fab753',
                     '.agents/skills/bmad/bmod.toml': 'd50c3a98fb1833f08faf31261ae1bae506aa1fc5383d043c7d8684545dc5a506',
                     '.agents/skills/bmad/references/help.md': '54c4e5c153d09dcbc69aabeafce10bf6fa9025ef5b88372934180c3de7fe329f',
                     '.agents/skills/bmad/references/initiative.md': '214b71394a689a0519c26c1ad10086ec34df1f3a22e8e960ff82d72df77ae7ab',
                     '.agents/skills/bmad/references/migrate.md': '423e90111d159e8b4416c615eaeb1f50ca158a9d54a20d06758f335eb639013e',
                     '.agents/skills/bmad/references/setup.md': 'f06566105352cb886232bee48096a6f511f72c9d6620d151f7c22c1bb92609e0',
                     '.agents/skills/bmad/references/tutorial.md': 'e963b5ed2b982bbb5ecc0d9261cce9200c46e9b1a2f72195717586e7db9649f3',
                     '.agents/skills/bmad/scripts/bmod_utils.py': 'dc9d53277fa3ad48626a75b3ce47eed67384d0c127da1fed0ff235187cd7ea0e',
                     '.agents/skills/bmad/scripts/config_utils.py': 'b49145a92b17429db6f849d3570fcb4e916b781b076cd68671ca46f577e292bb',
                     '.agents/skills/bmad/scripts/detect_env.py': '13fe4dc3aaaaa6559b67dc1a7796e18ed6e622abe2a98dd66347a2c882eb7edf',
                     '.agents/skills/bmad/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                     '.agents/skills/bmad/scripts/knowledge.py': '5f727246a9d01e3c00318c94d37f013455b9be6af88635435007aad7c84e37df',
                     '.agents/skills/bmad/scripts/list_templates.py': '5ad9164ed396fc8382a67ea3f86ea5d7737db5cfcd86a3dfe73692441899ff84',
                     '.agents/skills/bmad/scripts/migrate_v6.py': '373e6b46cbf8d323f779d3ca964ddf60174e2da3b69aceb759533be2b1fe6634',
                     '.agents/skills/bmad/scripts/modules.py': '466d5d8579b05cdc99e151ba984a4eb52ab11261b5319b945e30db2ad75e5438',
                     '.agents/skills/bmad/scripts/render_skill.py': 'e9f598afb5284f217d3f4a69927d14f41e9f61235a6fffdfe28661e66adf0988',
                     '.agents/skills/bmad/scripts/resolve_config.py': '52ddd2699d2777f3250bafddcb8eb1979b64ca2b23e908ccfe7fda31e5ca682f',
                     '.agents/skills/bmad/scripts/resolve_customization.py': '272a16082e13e69fb63e78895c5459a7e0a5244809af8092cbf4a76000567a73',
                     '.agents/skills/bmad/scripts/roster.py': '1694c771f564b248e2e7d981b53509f68529598f4bb0b2c21552a62aa6dc5e1f',
                     '.agents/skills/bmad/scripts/setup.py': '696b3e7027c501be3ba37b864b0144728eb1ca78897123e30c5fff255021adb7',
                     '.agents/skills/bmad/scripts/setup_check.py': '5e47a7255e7a478d335f0b41a130bf6adec2482f9f6662467ea478cb27530121',
                     '.agents/skills/bmad/scripts/stamp_release.py': '18b6569e84ec32fda15cb8eba9aeb8e0da697e6d7f31f790898b09439724544f',
                     '.agents/skills/bmad/scripts/startup_check.py': '24c642b5c3b9ac76339df392388e175f71fd8cb3b3ac00a2ee0068f1be50675e',
                     '.agents/skills/bmad/scripts/validate_manifests.py': 'c1d649d226350017af0914b1da506b5d9c5df9a8c7608ae4fb93087dd24ac5b0',
                     '.agents/skills/bmod-core-tools/SKILL.md': '152c613e91276fdd88affee8ca24912f8ca9fe16b5a2a8f62b260ed6f05d2eea',
                     '.agents/skills/bmod-core-tools/bmod.toml': '9e038116a43bcc90a789b9315fc6e2ede21c7e77912ca4f4fc2a870fcaa494bd',
                     '.agents/skills/bmod-core-tools/help/modules.md': 'f37b13106e512e8b85de092f425ec096c3cb8280259ff5ef6eaa7fdc910fe4ef',
                     '.agents/skills/bmod-core-tools/help/routing.toml': '140ed3851c250d6851dffd72754f09c202642329eda7041e457a4e101baf4c6e',
                     '.agents/skills/bmod-core-tools/help/team-adoption.md': '92878a5b0569d6f1bfe65359ac943e75dbcc0252cf0a1efcc2c9c7c72381a165',
                     '.agents/skills/bmod-core-tools/ingest-templates/template-document.md': '74174f4937e9aec9aa910b50f4806493278b410697de8a585064cdb36ed45871',
                     '.agents/skills/bmod-core-tools/ingest-templates/template-meeting.md': '55ed8cde3744f10368c1287d0a0b48c8bb9b0cbcdd208164cd09e06ea3d0b062',
                     '.agents/skills/bmod-core-tools/ingest-templates/template-one-on-one.md': '614366cf5fdafbd546366633b1c37c69f63ca591c9da65fd03578df41b433ba4',
                     '.agents/skills/bmod-core-tools/ingest-templates/template-thread.md': '4e9a90d343c7bddd4bfae9a7a8ef1f36f1ca4ddb8d271906437ea15a5a7431f1',
                     '.agents/skills/bmod-core-tools/ingest-templates/template-voice-memo.md': '18f7ac7c5c724eac142febda725b97ad09c4a5be7b2a0bb180f83a11ae9c7f2a',
                     '.agents/skills/bmod-core-tools/retired.toml': '67f15f4fa6782969fc7ec4b9ce91074330a88f580e5e5795bfb78b715cd60e70',
                     '.agents/skills/bmod-method/SKILL.md': '8d242353f7f6b457442ccf1bd99efe88d66fe7c5882b372ad4122caa7279817d',
                     '.agents/skills/bmod-method/bmod.toml': '7a136d7618aec0418a304ab4248911ef106e4bb899b389daf07e48cf99d7584d',
                     '.agents/skills/bmod-method/doc-templates/guidance-method.md': '363510b76e76cc0c9e783708b8addab37d526333bf5156f83d9487d216650a5a',
                     '.agents/skills/bmod-method/doc-templates/rubric-agent-readiness.md': '3cd5e42f79752ce0b3e564439fdc2af3aaf29bcd8dc2bfddc18add278e5db565',
                     '.agents/skills/bmod-method/doc-templates/rubric-architecture.md': '10e30adee1cac6bbdba2c9e8cf598939d25067dd37fe7bca2145c6278514169a',
                     '.agents/skills/bmod-method/doc-templates/rubric-planning.md': 'a4284a830ba4cf76677f127896130527e761c57811a52c09e1833955686d9ad8',
                     '.agents/skills/bmod-method/doc-templates/rubric-prfaq.md': '00a5b02f86a8cb42a88bcd25bd94815743ab3ce1913eb7ad84ca9bf71e19ccb5',
                     '.agents/skills/bmod-method/doc-templates/rubric-ux-audit.md': 'e4fe8441aa6e7b955dd755f476b246be1129dd226a158512dcb12b1f81185b4d',
                     '.agents/skills/bmod-method/doc-templates/rubric-ux.md': 'fdae3cfb6cb6f8aa74f8fe10bca0696c134f41f64797360b6748d2e3655d5abd',
                     '.agents/skills/bmod-method/doc-templates/template-agent-readiness.md': 'cde193563ea447328bfde40c858b0b96d85266ffa7bee01c83947ae0fccb0575',
                     '.agents/skills/bmod-method/doc-templates/template-api-design.md': '23969084bb137ae47042895ca66644c1290da6b94c3bf5e602d872010d66a6d9',
                     '.agents/skills/bmod-method/doc-templates/template-arch-enterprise.md': '58eafa143bbdd9220297e2e31609685d73ce1f64e22200f00bc6e5072b2cf535',
                     '.agents/skills/bmod-method/doc-templates/template-arch-epic.md': 'e91b1075021c15fe4f52940c0cc16d5e65124c8b3606a7e8323c574b8981ae97',
                     '.agents/skills/bmod-method/doc-templates/template-arch-spine.md': '887a76ff4b1d0f23623cfd73bcd8f895272ef486224646aa83b41be92416a952',
                     '.agents/skills/bmod-method/doc-templates/template-brand-identity.md': 'efe5a509e6534f9286807b3bf160b9021a493c40ab0ff9f55969bee59bf2c55f',
                     '.agents/skills/bmod-method/doc-templates/template-brd.md': 'a509dbbb47f0fd6faf9a6d7298c33f9ddf5f92d40dc5e6df0b38b2e806c7050e',
                     '.agents/skills/bmod-method/doc-templates/template-brief.md': '7a5fd4c91cf094780183e63154dada99819a45c896652c501a12562ab7d56ab3',
                     '.agents/skills/bmod-method/doc-templates/template-business-case.md': '24619c07e62a5a9b9d80fb68d0f1472a4ed33a4ae113264b30c23221e320fa36',
                     '.agents/skills/bmod-method/doc-templates/template-charter.md': '87a092da0e9a2795ed2600f937062d3c93e24f0b2a7bd0a3c0d4d58068d6a2d7',
                     '.agents/skills/bmod-method/doc-templates/template-decision-record.md': 'c574d37e00fc040d19ab49ec4d05f302ef6a789d1e531ecc2daa2119aece1f79',
                     '.agents/skills/bmod-method/doc-templates/template-design-direction.md': '2cfc1b96e74b9660362d097812da2cba17321b9e42b70f951c4b69e773601479',
                     '.agents/skills/bmod-method/doc-templates/template-experiment.md': 'b8e66c612743cb9de3ebaff2a5872226f2fcef6219b2bd03c7fc6f58f5874b1a',
                     '.agents/skills/bmod-method/doc-templates/template-launch.md': '36b70ca9f09a0d5d395cc0624a1fbd02dd08346e44fb2462951ec6057be67960',
                     '.agents/skills/bmod-method/doc-templates/template-migration-plan.md': '274c4190fef116e596e8c26c10b373cc7d7694e37922bbc64cfa616da4547e99',
                     '.agents/skills/bmod-method/doc-templates/template-narrative.md': '5aacd99e8ed55755ead75dc1148c9a414ba02508b1daeff4772a0d012be9e04e',
                     '.agents/skills/bmod-method/doc-templates/template-opportunity.md': 'd1f8700d6f805e4328bb42513cf8ea9ffe9e89d8b1c3009e8ad3ca273fafa811',
                     '.agents/skills/bmod-method/doc-templates/template-pitch.md': 'eaca6165909c38a22053d1117f36fbdc21fefa6a2498be804a67581a7cb41bfa',
                     '.agents/skills/bmod-method/doc-templates/template-postmortem.md': 'fe22b0c213d192eea9c3cc4834a1452b227e0cbd3fdb439b63bbaebdd955b723',
                     '.agents/skills/bmod-method/doc-templates/template-prd-epic.md': '11b3fbb13f62c63141b053fb573243f815ae4e5ba819e7fdc60a3fbea0113063',
                     '.agents/skills/bmod-method/doc-templates/template-prd-program.md': '086d64f255004326cc2ff2245771d098adacdbab5519c23b87048a691bb01ca2',
                     '.agents/skills/bmod-method/doc-templates/template-prd.md': '7646ca1c8d03d4270770a4884b0a22860287b4863e7e1d9479c28229ee9aee54',
                     '.agents/skills/bmod-method/doc-templates/template-prfaq.md': 'b72634d424c3d9287abc87d27c03910d314e13de8b6d8269abaa4fc443149e8f',
                     '.agents/skills/bmod-method/doc-templates/template-production-readiness.md': 'b305d03341cfc94424b78155a5349f2500e0515988f803aeb276bfa39853c358',
                     '.agents/skills/bmod-method/doc-templates/template-prototype-plan.md': 'f9fad90d76a41807c2d787d16ef3bcfacc8fc00154a2b89f79f2ea30f8de15eb',
                     '.agents/skills/bmod-method/doc-templates/template-security-review.md': '67bd6c806822d70da4d508c393630cf20562592709728ddc51c053126aef2a8d',
                     '.agents/skills/bmod-method/doc-templates/template-solution-design.md': '5bfa1b9d6e0aef3829546f885520f9b0d45ed8103df36b5af08a76d9eb746414',
                     '.agents/skills/bmod-method/doc-templates/template-srs.md': 'c07749564c5a21bc795ef6d344c88e60babc22bf9abbbd7baf12000ddd06bc89',
                     '.agents/skills/bmod-method/doc-templates/template-tech-evaluation.md': 'a09f6fced66e24d171cb8cf476c9fa318c80852fb8ab0240f380addc8aa5c9d1',
                     '.agents/skills/bmod-method/doc-templates/template-trigger-map.md': '476da7b196fcf972df2030aa0567773f4a31047e8ab2a739cbb700a0e6f6ed10',
                     '.agents/skills/bmod-method/doc-templates/template-ux-audit.md': 'bc118145dc4e98f76d3ca8193ae5ceb8eb46950b3c701ef5e046211c32214b6e',
                     '.agents/skills/bmod-method/doc-templates/template-ux-epic.md': '15c65a6879f5c224989dc9e1961ff3ab984efd0b4dec9d1c082bc44806f56d6a',
                     '.agents/skills/bmod-method/doc-templates/template-ux-quick.md': 'ebd6ac88d8ba0bb3a4ad154fb8434a92b808eecaba567af294e06158f46b36a8',
                     '.agents/skills/bmod-method/doc-templates/template-ux-system.md': '598b52737883160ef5ac37480f79c30a317cef361210e7743d12e8d80fd154ff',
                     '.agents/skills/bmod-method/doc-templates/template-website-design.md': '69fe121f166fd11db2dab71a4975a06ec242e86006f233eec1e93e087e7df75d',
                     '.agents/skills/bmod-method/help/altitudes.md': 'ce81795d4c1f924d2ba499beb77cab3a7a1a28cc2b94a922d06e4b14128e4ab5',
                     '.agents/skills/bmod-method/help/analysis-skills.md': '8c5f8d52fcbaee70ff5509370c28d3ede7a05084f432ebe92ce496ba6c2c04d3',
                     '.agents/skills/bmod-method/help/artifact-lifetime.md': 'e1148491b9ce1671ccb89601d065260042176ea913dfa47d8ece0ce0d8ef17d0',
                     '.agents/skills/bmod-method/help/epic-sizing-and-inception.md': '128227338bd2a0e5898e216429e73ad755d52c34154d1e82745e869f713d4289',
                     '.agents/skills/bmod-method/help/greenfield-vs-brownfield.md': 'b0940c7699a1cc7f5e207664c2b18964297e64bdee228ba6dad5ba8c043cd665',
                     '.agents/skills/bmod-method/help/implementation-skills.md': '8690e26902d9ff1c4d664765f7e692f1ec2b2ffa5baebae35233cb6a7fa3bdbc',
                     '.agents/skills/bmod-method/help/monorepo-and-polyrepo.md': 'a57c89b21041b384a9f6531aeac1a8c5a160e60f0fd6b3a9d3df65ff33080f20',
                     '.agents/skills/bmod-method/help/multi-engineer-teams.md': '2711283bf4a6e95fe41f28f9f22fb0a05b89ba8456f2ec7a401e567ee4417d64',
                     '.agents/skills/bmod-method/help/planning-skills.md': '12908f4e515b1a24a3ebc16356efa0704ef927a21ac935cda40484e8c6a7ece6',
                     '.agents/skills/bmod-method/help/preparing-a-repo-for-agents.md': 'b138a8dc8821d54831d6a8355a159d96f591f193523922d96c361ef970cadefc',
                     '.agents/skills/bmod-method/help/prototyping.md': '8371fb746cb3d93d55f2957b2e2125da985843fa11f4cd6f19f7cd5c79ece65e',
                     '.agents/skills/bmod-method/help/review-choices.md': 'e90c3105d751aaf289e0e6eb57ffba588366e131a88fb4334409e1391dd36cb5',
                     '.agents/skills/bmod-method/help/routing.toml': 'fc32cd8f92002b79b6b99ae589032079b76798f136490a086947dfc930a48d08',
                     '.agents/skills/bmod-method/help/team-rollout.md': 'b3bec87d558767d3ceb999191487ed88923693ad05e73ee2e48e061f06d639dd',
                     '.agents/skills/bmod-method/help/ticketing-and-epics.md': '33c53c6d6246f08711f048091bc5d7d11980ac4263aa91d9c4ce1f2f6b0f39af',
                     '.agents/skills/bmod-method/help/ticketing-setup.md': 'cb7bb095dc5bb49c8736b0984d5ef1b1a2dc4e815fcf61a76e7c4900f2b84bd1',
                     '.agents/skills/bmod-method/help/v6-to-v7.md': '4302313be2190bed7d0a0fe6439ca2e357a9ffa2bfbd5095cdda34714bd8ba7a',
                     '.agents/skills/bmod-method/help/validation-skills.md': 'd03eb16aca7034fb9ba38fcdad8b1dad540f4e7867e7938518fff82fe710d859',
                     '.agents/skills/bmod-method/help/why-bmad-and-sdd.md': '2fa70eb74580e47383dbc2791c610a6ff7c815a3a3a53026327d857c845557b6',
                     '.agents/skills/bmod-method/help/working-in-an-organization.md': 'a4a691b54a874a78fc08859e1acfea1624ad665c06d971f0a2e14f8ef2c7d761',
                     '.agents/skills/bmod-method/ingest-templates/template-discovery-workshop.md': 'e3700acc6d796d5fa271a5d84144da91f4932d2925b98d0bb8d4020fd03f94d6',
                     '.agents/skills/bmod-method/ingest-templates/template-retrospective.md': 'e51eced3cb67fd058b22b64eaac8d6f87a701f20b9180ecc644fadb2c26449d7',
                     '.agents/skills/bmod-method/ingest-templates/template-sprint-review.md': '04456689af18f58fea8aa632232b27edb9b594cfb6789fdcbb11a10eb0a4f3e4',
                     '.agents/skills/bmod-method/ingest-templates/template-standup.md': 'bba65a9f82ab193328fc6c6e855036492de8eac181b02bc3731d56e2b84f78fe',
                     '.agents/skills/bmod-method/ingest-templates/template-user-interview.md': 'f0c04b1557e0eb3d5156d6d2507ad19def26decc59775291fdc1db809c5fe9de',
                     '.agents/skills/bmod-method/migration-1.toml': 'efb611e30a9f976332a5b072814166a0f0972dad9c857abd8dce48c73c437440',
                     '.agents/skills/bmod-method/migration-2.toml': '32921ea00dd1648ece93b8ab4e57b073da8eb620357dcbd2ef2586e7083df667',
                     '.agents/skills/bmod-method/retired.toml': '181ba4ef41ded1f5e9c32d610e69e622ebdc3dfb98afe918bb208128484ab266',
                     '.agents/skills/bmod-method/roster.toml': '74a2bc5183ce7c45f9662c1521c461e61ed098d66efa16f2a3aa53646e16c4d0',
                     '.agents/skills/bmod-method/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                     '.agents/skills/bmod-method/scripts/spec_lint.py': '633778fdd3901320573633e203beaae7ea19708c471a0095428b204782dd0b08',
                     '.agents/skills/bmod-method/scripts/tickets.py': '5d29d13c9f117a7fc1da0473f73083d8090820a4797122f41f93c7d9791b4e27',
                     '.agents/skills/codebase-wiki/SKILL.md': '9ee38deea04c2403ab0d9c6af7aa810cc49720da5c3d33f11dddae28f5ea82b4',
                     '.agents/skills/codebase-wiki/VERSION': '179a5390966e85c2071a87c1b31de13df67460665196f6529f8c4986842f81e5',
                     '.agents/skills/codebase-wiki/agents/openai.yaml': '9271764c5926e0b6bdbdb6dc3c85b993239457af0fd8afb1bf5d4eb5ff69f16f',
                     '.agents/skills/codebase-wiki/assets/adr-template.md': '997ef0b94714ec9f4f55eb76c5b8f90f1b8a662e12f6e0d003c1ed8bf7abac76',
                     '.agents/skills/codebase-wiki/assets/architecture-template.md': '08989136ce9397b67a20e42da1dbc19087e5e0af56f1d6fae2d40f691e00de6f',
                     '.agents/skills/codebase-wiki/assets/business-process-template.md': '53ab7f3ffdbf2be82ca91e40b002368d2540831cd0220e600dd79b50bb98fac3',
                     '.agents/skills/codebase-wiki/assets/business-requirement-template.md': '836f1ebef48394332042215fb93936011df339d577b5bdf2c9313402aef4fbb5',
                     '.agents/skills/codebase-wiki/assets/business-rule-template.md': 'd96d6350067d39325e5157713fad7cb01cb679e1b59686138bc695ca4cd73351',
                     '.agents/skills/codebase-wiki/assets/code-audit-template.md': '30fdb37c64cf1993315ef970e73ae722ef6cb8ec4981a2c4f5449f22ad062340',
                     '.agents/skills/codebase-wiki/assets/dependency-template.md': 'a8a0938561f73b2d4c219078f19f3e073892f8ba037b5ac8ac54877e465fef6c',
                     '.agents/skills/codebase-wiki/assets/entity-template.md': '3b5fb91091cfabae861f7eb392a7fafd1c99881f0f81041641b4ec026e0d8a81',
                     '.agents/skills/codebase-wiki/assets/index-template.md': '9e3cda87423d6b864a1c6a3fc17d6c62c3496df83f3cb559af350cdbed1a2ab7',
                     '.agents/skills/codebase-wiki/assets/log-template.md': 'c972b51bd8960efbae76fd22b803c341f18ad5589eef336d828d1d37d531472e',
                     '.agents/skills/codebase-wiki/assets/module-template.md': '143f3ddc4940701781bbfe50a33038937e538691924acc824cec02e1b98ec435',
                     '.agents/skills/codebase-wiki/assets/overview-template.md': '82326001b3909f49eecfb477c65f9b33535c5bdc2c7958014f03a8a152481ccb',
                     '.agents/skills/codebase-wiki/assets/pattern-template.md': 'd67e94285fc7f12b2840194762358f8b105e9a1c3319a5624bcfbb619cfc9594',
                     '.agents/skills/codebase-wiki/assets/project-function-catalog-template.md': '8d7814175101eda405d599de0a53f7b2edc7f27f839c7d6853dfc9d955604d35',
                     '.agents/skills/codebase-wiki/assets/synthesis-template.md': '45bb257325b139ffe54f2094f13cd364dd5ee96a535434462b5a8d0b199aebbf',
                     '.agents/skills/codebase-wiki/assets/target-agents-block.md': 'fffd323ff097f56cff42569c3a583abc5834ac61e619c68116acdcf39402168f',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/architecture/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/decisions/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/dependencies/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/entities/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/guides/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/index.md': '86343caab1719ffae12c8e5d90ad49dbab4b9061aabce8c3b419d9346e46eef1',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/log.md': '8f4d65c7c434ca6882fbe0a499cf16447b45adf7e343d8e0a91ccef964a9e4d4',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/modules/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/overview.md': '75bb18d2cd3c907f52ce3659ddd8c453dceb3308d99641e178facef42faa146b',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/patterns/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/processes/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/requirements/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/rules/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                     '.agents/skills/codebase-wiki/assets/wiki-starter/synthesis/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                     '.agents/skills/codebase-wiki/bin/tgrep-manifest.json': '7e33ba32fd52af6c6ea03f3023d4487d79a7d2823c7e63e3232ca3c0737b6f69',
                     '.agents/skills/codebase-wiki/bin/windows-x64/LICENSE.txt': '968a3f0abba37c91bc9d62164072c706d07db794e38b804cf1fa519d90d3547c',
                     '.agents/skills/codebase-wiki/bin/windows-x64/tgrep.exe': '9b90e4446e2cbf05e1da086547501e35d7b32f0f6d5f687548cf270b07fbd9d7',
                     '.agents/skills/codebase-wiki/capabilities.json': 'fc61c7accb20fe6e0354933d04b636642078c9a7b00c9abd2c5fb1fd90986a3a',
                     '.agents/skills/codebase-wiki/references/adr-workflow.md': '24c21d699fc1463c9a285fa5db1fa159a7d89b2b9f3277b52433ffb948a9644d',
                     '.agents/skills/codebase-wiki/references/code-archaeology-workflow.md': 'c511f7c9fe41bcbfb20255c5089f5808f1e524e9e5d0d52a0a5e2caca89e7b22',
                     '.agents/skills/codebase-wiki/references/code-audit-workflow.md': '9bef581dd0bc308290d74e1a6d711f60c6a3fdbbc45fce7aa6824e7755f35c83',
                     '.agents/skills/codebase-wiki/references/follow-up-actions.md': '5a2ba02d617b9564cdd3b086188984f0a28bfbcf05684108597eafa3afa70c82',
                     '.agents/skills/codebase-wiki/references/framework-maintenance.md': 'bbe3f935e423e8cb1dc709f1c5545683964e4788719237b8fe0238985931799d',
                     '.agents/skills/codebase-wiki/references/frontmatter-spec.md': 'e7cc98ac570ac970ad81a5df73ec418c9d24f7997061fd87b0bd1c54c04d568e',
                     '.agents/skills/codebase-wiki/references/functional-exploration-workflow.md': '92c329bcda0c4b33be6d91a189af7960d100892fd033637248f49ddf78ddb93a',
                     '.agents/skills/codebase-wiki/references/hooks-specification.md': '00831172e2d8ec47cdc7290bcebc7ff8dd2fbf2ee6adb82e8e0d5c9bd8d1e9f4',
                     '.agents/skills/codebase-wiki/references/ingest-workflow.md': '36c6510d8d44bc0616f4c42ddbfef115077109bf8587fb44814a12bdbd38221b',
                     '.agents/skills/codebase-wiki/references/install-workflow.md': '9055f2635b05cf634f2b57bc2aabbd8a00db77f01ce159af7cb32019f9179a1f',
                     '.agents/skills/codebase-wiki/references/intent-routing.md': '5397e36f7a3ac894834ed1b41bf9ee3f12191e952aa8753c3039e779b1d690ab',
                     '.agents/skills/codebase-wiki/references/lint-checklist.md': 'df4ad401ca80defdd942e77be7a46775c299538cdfb5f38f164c6387cf19a7b1',
                     '.agents/skills/codebase-wiki/references/log-operations.md': 'cb6515a4f541a687d59a5be5bc2cc74c256680cfc5d1cef4a0c151402589e1d1',
                     '.agents/skills/codebase-wiki/references/page-types.md': '0f1291deec1baa754ea515d2658e63755535698bf3612f0e56b07b46379818f8',
                     '.agents/skills/codebase-wiki/references/query-workflow.md': '398ac7d90864a4af6a0fdc2a1f1dae848f09f56bda38325cbacd1e20dba0d9f3',
                     '.agents/skills/codebase-wiki/references/resource-safety.md': '08c30065346a7e5f1bc3152a791b046295cf5c93a69ff6c2e8a5b8e3a7906e05',
                     '.agents/skills/codebase-wiki/references/source-discovery-workflow.md': '59f206a3bdb5a4a7aa5f7ea0d05c7e5209d90c6f2857dbac634d10ff1ae55126',
                     '.agents/skills/codebase-wiki/references/synthesis-workflow.md': '9c90da619f8fc1f269b6a89b7bc62d2a7a4cda6043614b327a95efefd65507cc',
                     '.agents/skills/codebase-wiki/references/visualization-workflow.md': '953c733ef3853557fb8060457811cd789df73ecdb199234995f52f35851459e9',
                     '.agents/skills/codebase-wiki/scripts/adapter_checks.py': 'a6addad72aecc8edb2af7710e9a2f2d1fb98df076594934cacd16efb955d72e6',
                     '.agents/skills/codebase-wiki/scripts/bounded_process.py': '9fda0fb823a51b237a21280a05b32c915a8c182bf9c875af7d64d94429ec2355',
                     '.agents/skills/codebase-wiki/scripts/check-dual-entry-sync.py': 'a2a57b8207e434da32af330f839e6643896ca4481887f1ad1cd7259a39def799',
                     '.agents/skills/codebase-wiki/scripts/check-stale.py': '8d7fca9adfbe022804d4d65ace275f3560de2ede0eeb119dbda30e345e84ed94',
                     '.agents/skills/codebase-wiki/scripts/doctor.py': '6dabfe61c62b32b506b2053d1b259d2de8d0999b6baebdd003fa0473d79e13cb',
                     '.agents/skills/codebase-wiki/scripts/explore-functions.py': 'e176afc053ced17ff6323b2cf3b2d68bd92375dfba87dc3bfa515ffb3372e644',
                     '.agents/skills/codebase-wiki/scripts/frontmatter.py': 'a33b588e1f06e1d69ac77ae7e51061e5df1c441d658d9c4a5a86f9f4a54b4368',
                     '.agents/skills/codebase-wiki/scripts/functional_inventory.py': 'b89a0085b422469f4a96e0fe1f690992b2e38cdd332d86fc597da3d7dfa6d3f5',
                     '.agents/skills/codebase-wiki/scripts/hooks/common.py': '5bbbd3a7e3ba44fe62eefec748cefeaed6758c1e68d4f2d3e6d56f9d9708b5be',
                     '.agents/skills/codebase-wiki/scripts/hooks/wiki-log-reminder.py': '0584845d838a85f3664ed11383b359a9c7ba5c70b7c5d7c56f26f13d18b86813',
                     '.agents/skills/codebase-wiki/scripts/hooks/wiki-session-init.py': 'a79658b36272347132c7e91ddb2669e67e89b3b53af1679e9766dfe237a9a782',
                     '.agents/skills/codebase-wiki/scripts/hooks/wiki-write-guard.py': 'a1fdde87fd5cb6c301f33694c552fde2ee4868de1c896be8a17a004657e93e74',
                     '.agents/skills/codebase-wiki/scripts/ingest-coverage.py': '3b3e29d693fb76503a42362dbc1106bd1598da47ed0ec8ca6c334ad5738182d1',
                     '.agents/skills/codebase-wiki/scripts/ingest_coverage.py': '6e8f8d22ef2ff6e9c52b911c4b5cfafd56ac1b0250c053235ce788683d453d3a',
                     '.agents/skills/codebase-wiki/scripts/install-framework.py': '746b2bf43d4f7dee731767e28632c60089b516959f14d2fa91a0c4240009693b',
                     '.agents/skills/codebase-wiki/scripts/install_state.py': '872543220828bd7b45dc710f0a73366294a7329c8c2f01b3a6780f4c7c091cfa',
                     '.agents/skills/codebase-wiki/scripts/lint-wiki.py': '8c4418f286fa0efc6baa96a9bf602eed717b8809bf2864318e6e55e476139929',
                     '.agents/skills/codebase-wiki/scripts/offline-git.py': 'f43a6328e1b218b8d091088708b65977f248ff52cbbf5b2b583c083407ce5157',
                     '.agents/skills/codebase-wiki/scripts/offline_git.py': 'bddfeeed1d9456d8a262869fd85072c6cc7c0aa13f7c07637e01b4db1bbe0a60',
                     '.agents/skills/codebase-wiki/scripts/parity-check.py': '3332564ae8bd1b24babaaf0c1283282870a23b95da01e93ad2a0226e6c7507f4',
                     '.agents/skills/codebase-wiki/scripts/project_scanner.py': 'cf003cf6b4b9740d7642e5b200a4829e2a3918c17c2cac66ba9f059486fa3724',
                     '.agents/skills/codebase-wiki/scripts/rebuild-index.py': 'b62053d626c747e6a78cca11ed47de28fec683671bb16a14240b05286733eb58',
                     '.agents/skills/codebase-wiki/scripts/scan-project.py': 'c4cbdcc36acbf8dbadfeca4537e60935a66eff1d552320612707dbde3eb1f46b',
                     '.agents/skills/codebase-wiki/scripts/tgrep-search.py': '53b2e09b18cda940301dcdbd82b68f127939113861ef76a58903af7e75e10dd4',
                     '.agents/skills/codebase-wiki/scripts/transaction_io.py': 'a2af7b97733c34616d825de37d3fb9fd670cfea02ddc86d1af95e62102f33e06',
                     '.agents/skills/codebase-wiki/scripts/validate-code-audit.py': 'eb9e1835ef6dc73aea71b95909d2e1f77fd7af7d5d36fbd34a6baa099ade53ff',
                     '.agents/skills/codebase-wiki/scripts/validate-frontmatter.py': '724652d19832bdc481c0a50bf55348907f5a1f4038ce8f077d5d5d24e99a893a',
                     '.agents/skills/codebase-wiki/scripts/validate-log.py': '8c3b8b6dcc54f2a3ce73ca977738b6bcedaa25fb3a50accd3295d02487a36f57',
                     '.agents/skills/codebase-wiki/scripts/wiki-stats.py': '73e7774695cff737dd28ab8733673b97f39f70d5a54363179086c70255922674',
                     '.agents/skills/codebase-wiki/scripts/wiki-visualize.py': 'a22e56513d2283988e37eb41be3c6adeb4c6b9dbf04f3147ab95c0389e51153c',
                     '.agents/skills/codebase-wiki/scripts/wiki-write.py': 'e2375b8085f6138b0aaec378732a9dd5635bb16261d833d593e8d93fc8ef3186',
                     '.agents/skills/codebase-wiki/scripts/wiki_links.py': '8f36eb8c15b7830216f6f4ccd758e5102489589c7fd170f171073026b35eeb64',
                     '.agents/skills/codebase-wiki/scripts/wiki_transaction.py': '45970a35b3649c872aa389783526eefbebe82a241dbc3a3a4552969a29ac5195',
                     '.agents/skills/codebase-wiki/vendor/archify-manifest.json': '980418e6284e6e434fd7b9c69105c394d7710f4f06f204f74df843d299358b38',
                     '.agents/skills/codebase-wiki/vendor/archify/LICENSE': 'b799ab081703e7821ae5096d2c1abdf14bbdc75e8ea1c4045998c36ed6db9706',
                     '.agents/skills/codebase-wiki/vendor/archify/SKILL.md': '93434ad579983f4cff639c2b7230c311e0785cc48a25b66b1498e1802be7de91',
                     '.agents/skills/codebase-wiki/vendor/archify/THIRD_PARTY_NOTICES.md': 'ae6f236bd0aef72bad196099aa8687cccff6e01cc3a60e6c32bbad688266f678',
                     '.agents/skills/codebase-wiki/vendor/archify/assets/JetBrainsMono-OFL.txt': 'c1ab7c666206842a02b35b30770dac0d7a10156ed401c9defc3f02a754d89e90',
                     '.agents/skills/codebase-wiki/vendor/archify/assets/template.html': '4fe243de7448f83d2123e987db5ec2539b662480a6e3ce3c90deb9e0c9ad11ef',
                     '.agents/skills/codebase-wiki/vendor/archify/bin/archify.mjs': '175906c2287e86667ea7b23c829d2beecf8d62c920cabdc81579ee1cd8395206',
                     '.agents/skills/codebase-wiki/vendor/archify/bin/delivery-update.mjs': '24d92f908d91ece10ddcefe979f7950f9250023813c41777022ae5d948aa8e2c',
                     '.agents/skills/codebase-wiki/vendor/archify/bin/finalize.mjs': '8eb3fbe4724962e1bd02a9e47a54315c87697167f99500fad49cd8ac65886f64',
                     '.agents/skills/codebase-wiki/vendor/archify/bin/open-artifact.mjs': 'b0ab5f37c4f4556f76040dc862744afe9d4b65f319f35e1f9b505e0344b9c409',
                     '.agents/skills/codebase-wiki/vendor/archify/bin/preview.mjs': '95bdc09c7ea2679f137bf1bf4248cdb401a54da979ff4a16d518caafeae0070d',
                     '.agents/skills/codebase-wiki/vendor/archify/bin/recover-output.mjs': 'b3f7db21b3fc5341326207c1259aa787730120f42179eff50e481b0c6ad1e2d4',
                     '.agents/skills/codebase-wiki/vendor/archify/bin/visual-check.mjs': '394ef7f4a5aa64592395c12f3dcbf5013f3961a5074cd8ce00e5c2a05e208469',
                     '.agents/skills/codebase-wiki/vendor/archify/brand-marks/README.md': '8b771a16322ce9ea47fdc00b9935e33adf0f3af608f2d735235443e15ef622e2',
                     '.agents/skills/codebase-wiki/vendor/archify/brand-marks/catalog.json': 'e1a6c555cbf8ea36fb8100a4a25824e7ab87bebe9871e450ba05b6dea3b036d6',
                     '.agents/skills/codebase-wiki/vendor/archify/delta/architecture-delta.mjs': '80f25a93c1ae6f40ebd6c066a3cfbff468fc48f258755d3740f6347a45ebe7a8',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/agent-run.lifecycle.json': '5ba36f5ce91ed428cb48b599e275424916d82b619b9a3231cbd1bbc3966fc54b',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/agent-tool-call.workflow.json': 'd67965d50872c97e4ff3476271e645bf19fab6b3ab44e111bdb44b063e3aa36f',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/archify-dev-activity.timeline.json': 'e9c8d76528e8c38a68d9a8df2499c462f6b9633292ea43bf33350546ef2fd3a3',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/archify-repository.tree.json': '970617ee844ecfb1bb792c677aa8b85688abfd2cf8ab2365dc03ea9e26e6b9c7',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/async-job-roundtrip.sequence.json': 'b8c6c52f1763ede2933c77deb8da59b3e06917bc41d27e66df896136456b859a',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/brand-aware-delivery.architecture.json': '211c126ebdc5f0124617b1067cecfb858143a1a18fd10621d01f5765c7de3b5d',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/cache-miss-request.sequence.json': 'f8486daa803fff6c295cecca4604c561fbbf9acb2e83326022b5a87639e8afe6',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-platform.base.architecture.json': '81d55a2e86fc39f6473b32dfba986a12d3b7a705a95821844865b1dc831c9fe7',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-platform.head.architecture.json': 'eb4ae056035dd3316414a5d7f6599525107b5d1af7bedbd905460ade77daf5c6',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-request.waterfall.json': '55a5f74699a0f0e44018a4a000556d43c90430b95f39accac6141af8318b5133',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/class-payment-processors-rendered.html': 'd94a3ea55770d1cd2685a7ad6bccf194acecf07b505f210ba56fd2d3307d52a5',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/class-payments-rendered.html': '40574bed3eb6ad5ecd1325f41597335676bed7242912f41ae2876af183e5a874',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/dataflow-product-analytics.html': '3ad4b3badbcd6440d1ca06ed87070e7e1ebe851840bcd8651cccd4536ac3f99e',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/delivery.explainer.json': '188cf8777816ac034dd5a92b04bf427b0f1a8dbfa0956ae072b2d4091427806c',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/deployment-release.lifecycle.json': 'e3dc105d03c1c9881160006cdace23cb5d8533803e337caf0ec287c64e775275',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/erd-orders-rendered.html': '3d0dcdda77c8436762c0b4e07c52457d5b16543cddc5e6aaf1f47d099b17a694',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/event-stream.dataflow.json': '3bdd77674282009c7c68d588cf8a3c495bc98a3be1b9c45327fd1801a6f83a23',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/example-rebuild.waterfall.json': '77d610013a5aab031df739c207b66ebc26e1740371b51da06956ecf06b5e9929',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/holiday-planning.workflow.json': 'b98354f921ca45842fed235db09fd4f19d94adc16865876f438c0d699d05e1ea',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/incident-response.workflow.json': '630be98449925d2716ecb8439f404b2bff5fe65ba905b0ad0baea6d96890c526',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/lifecycle-agent-run.html': 'c31f00939790af2b9f417d2dd440683382cd3f49c7d91d13953b5b1bebdf755b',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/locales/de.json': '77975293855578923fbbee29f478d9d84002c04d6a7b3e22cd9db8cf3fb414ba',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/locales/fr.json': 'ea1af868932eb22761094a4950b769fd0634430fe706fc4ea4335eca7f0529bb',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/locales/fr.partial.json': '8958a8354ffccce2ce63ac21b3f8a0f131086f532832445a3fe7feff02200397',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/locales/it.json': 'be8cd15fcd0311521dc8ae1f35bbcf8e33a180e20e5ce94fd0d65dec4e147e6b',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/locales/ja.json': 'bb6d66d7e1126c5c622423317a536728820d3fe686be90d0c9cc8f6ca4ff3e67',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/locales/pt.json': '8e3c6a054183e96465bd882bc23d38eafe19c0484eda5709f4e2b37e132e0731',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/locales/ru.json': 'ea673bf7156d87ac43d754839155a1a145aafa481b5de540e04d1f8d3ec008d3',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/orders.erd.json': '1777a374647084466f4d7ce3a968004be6ab70ac9cf82459b96bed7c556cdfdd',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/payment-incident.timeline.json': 'c1f535b3cc915ddd47ecd7df4e3ef02c441c8c3191daced5cf4422cff8dec95f',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/payment-platform.tree.json': '1e99f37b3845d67fa97c9a2ff33109981c23bfdb0d03ba05b7d92944dcdfc61f',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/payment-processors.class.json': '98742b997db4782981460e8110e5fba899d8500c92c086aa867c5c62c3b89222',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/payments.class.json': 'afba837f97a041e14687cbe8893523232c4afad7afd922d9b128606d1b3f12c8',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/product-analytics.dataflow.json': '8a635db9e51a5b1a8d2955b9d66f5b9a450e0a298432ce8f2e2f0be11f372e05',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/production-deployment.architecture.json': '610a5614667e8f108bdcf1769c9d7af5c3ce0fb62be3ea50550b10eb752e4bda',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/release-delivery.workflow.json': 'dbd5c174af66296caec372e7214cf4df7158b50a563508e16826b95ab8d1cd6c',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/sequence-cache-miss-request.html': '1d5900665532daa696681210023e08b95d6858c96781b4bbb26c677c301bcd0d',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/subscription-billing-rendered.html': 'b4f11e17fda7ed78ef818367f71de4898bb43eafe0a7757f26f4e1277bf16ec3',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/subscription-billing.erd.json': '89945699d92b9cc0ab91263cf38a07c350867d260eacd5d8ba1dc835fe2d22ed',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/timeline-archify-dev-activity-rendered.html': '692d8b48257e227a9ccc6a699bbbdf5a48c07cbcd08557bd8b48c1ecb3848aaf',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/timeline-payment-incident-rendered.html': '222c4995eac9e1ffcfabc1297174504f462149607ead1a281607eaaf9f73dcd8',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/tree-archify-repository-rendered.html': 'a000d17dd87414ada14f1e5039e95cb0504f7194529db336d72a2f2369d72a07',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/tree-payment-platform-rendered.html': '1f7b0a95699d6208fdaeda801cfa7e261b8ced13ac17be3de86dd5246987c250',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/waterfall-checkout-request-rendered.html': 'aaafa380d6eef4cebd8a7461ac1e7bbeb960b4d445139ce447b86af6caf6db96',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/waterfall-example-rebuild-rendered.html': '873b684dc631e1942979c5d02dfa4d789d24dc2a30a7b32abdd7df533c607006',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/web-app-rendered.html': '37b490991c6eaa483b36bd37b7886ed52fd5a10f2351131dbde8197807c07f73',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/web-app.architecture.json': '95e051b27a9e4a3307e194c0f666fca4af51470be7e2228d400ff48aea5b353b',
                     '.agents/skills/codebase-wiki/vendor/archify/examples/workflow-agent-tool-call-rendered.html': '38220f39f8110f9f0b1fdbd96fd750bd33a3750de45dc2913827e3fc30224c85',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/browser-check.mjs': 'cbbebfca2cb58cde0791f349e4f13490c0d085ce2f8653279139cf2aed334677',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/charts.mjs': 'bb49c5e8e5d6ba70a511d292dbac6a47953a010b67a8563e5f68222c7b220390',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/check.mjs': '151211edd6f1b842ee63b1aef8682cb68e6237ce3b9e7a81e09667420f2b9b3b',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/diagrams.mjs': 'bb4aae343968db5a5ad70c368ad41dcc9d2ac93f3ace02645059daf33cab16ba',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/diff.mjs': '0851a6b9715a3f277308cb88c84a5ef5fc943f09a9e0a391a573438fe8a30fbb',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/inline.mjs': 'e024b719a365077b547cb3d50ac9909db7e080ca5bde62387e5d62ead3f819f3',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/layout.mjs': '656232369fe0394e35f827c1b5295fb8f14d315e7fa53d5f16248440519736c8',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/page-bundle.mjs': '1d4fc3f65b4eb4207a0c3b86a2968310f931a9b945fcd1fc3021ce98a29f7310',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/parse.mjs': 'dd0d05672e92453b1b1cea31372792cbe03aecdd80f21e2f3aa0eda49d3be853',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/patch.mjs': 'b2721021de474431537705d696325ea01eb946e9095e8476fad1802d2fb5be4d',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/prepare.mjs': 'd8ff050738d7c858d62641b069455482814de0c4bdf7c0872d0a2a663b1b0643',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/reader.css': '20ae425a84157c2d478241250975e74fca8938b47b85c5414149710ff4a3538f',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/reader.js': '202d3ad200accd89a1484fe64610d9bc8bb4544c14c3f51522ba74f965b332c6',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/render.mjs': '415c8c0638f42abc3b96f1b105453780678f1e33a9994f844cfbe4833670f25d',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/revision.mjs': '29032cab30c03b2e4c48730f40175e0e59aa4794893c02e5ae38668776c18288',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/sources.mjs': 'c6aae2ef90b6e49d16c1ccd5cfc5351a7716b8f9150e1c261dbd6ca8b8ca9ab5',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/validate.mjs': '4e14063082b4bced482e0d2f771de5b29ef805677fcc354dfd283b9e16bd1b0a',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/LICENSE': '311bccc30de6f7b9cbfb64232bb0c911ccb2191abe316550813ae25b2c7925b9',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/README.md': '47cb1894b1d248c49b7d79590a97fba294b090a7f2bac178a85baa79f2dae0d6',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/3DKXF73K.js': '5901afffb8349d0cb095e93494e8d3f36f09497b28a9255e066c52b6ce0a6c31',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/42UTT654.js': '365a5dcd61413ed715d375c053466ef89652aaa5065214720045d22d3198d7ed',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/DKTLEL5E.js': '91864eed78a6a3cc9791d20fb9b61fd8f458c12101662883cd23e755fd2a4cb6',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/EEIX5ZYH.js': '1e097466abf989151f92368e6ff7cb463e2ae191724e307ca2d004a58126b651',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/EJ5KOXYD.js': 'cb84c22da57a11eb988d4e671b12ff17018923619883ddf49cd0b0ab270c4bbe',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/GUJTEFZK.js': 'e8584ce5872c50c6370efc1fbce911848506d84ff6fa88e4f079f412b5e2f068',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/IZOKQ2GT.js': '80d3ebe446ae5447bf88c7f01b762478f51ce8cdd6e270b90f4b58534fc363f8',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/L4LY553T.js': 'd574102b3e5499e752513c2ba75f152cd447b9f81d877ddffd37faed0e7dae16',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/MSKIJHB2.js': '94317f9dabbe5793c8ed57a298b5a68474fcca6c62ecd07fabd9a3c6f15d3e23',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/RVARI57O.js': '3dc7661b060578920eab83aafd1fa261886e7e331d44f8f5d2f34bd0804027a3',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/UKSIWDDN.js': 'c0f5a984eaefaefa550d525670624e9d426bb7280ba33fcb5f9fa8adca804fc3',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/UPTXNAXN.js': 'f2fc18109dfb5ca72ea43c7951c4ce36d20a890b2fefb2d531fa751aa9911b87',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/XTDUIGUI.js': '1ed02bff674691de6cb6ce6b3863fb021b1508f33b992515faeac876d0716c39',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/YAYTP6L5.js': '9246835c2b1544ab95dd1b89b7ce4cfaa2a89aa26873f3d52f7e4a17ef957da6',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/core.js': 'ac428c1ca244f030f363e0d0f12e623df92c1439d2a211310d1ff73f0ed224a4',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/pie.js': 'a2bc92d2f8842b476cdb8a039455493db2c71d6a4e3a1b3dc97cfc1f409056d1',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/quadrantChart.js': '9ac8fc714b3973854efdd960fb6831c973e72624bb9b0bc091ada8958794ebfb',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/radar.js': '379748e709992f9e242028ad4a1b103f75ad693a84331c8fc33df0f258a7a9fe',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/sankey.js': 'a789e591ba81fd434418a64561005caf50760f11cbaa9d4dd589e777bbfe8e36',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/venn.js': 'e4bc9943916a8ce8b07d0848eda99d38f7e8334708998a5d951acf27a5f4a059',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/xychart.js': '817de14381d9ba413dc70947824ff2538ba532c232592035a5b836094434e4bb',
                     '.agents/skills/codebase-wiki/vendor/archify/explainer/writing.mjs': '1030bc5b09f932e805f87390d8b51a1a23bc8dab2cc02068873621e26da8781f',
                     '.agents/skills/codebase-wiki/vendor/archify/locales/README.md': 'f1f59d12d490927bfdb804b1a71e76ea057f2ef8dc1d98f9aa053343e0f80056',
                     '.agents/skills/codebase-wiki/vendor/archify/locales/ar.json': '4a8d5c821a16fa94c97b68784481841c323e288d841acd84ac8415c063483a9f',
                     '.agents/skills/codebase-wiki/vendor/archify/locales/en.json': '1e8b43d8ba6d8ae75c2b393b2edb43cac5e142f33cbc2d1a2351e0e8baf9e1aa',
                     '.agents/skills/codebase-wiki/vendor/archify/locales/es.json': 'f2b971994cb9f7091758e605931b4b4959103ed0090916fe281bfb2f2e1e5cc7',
                     '.agents/skills/codebase-wiki/vendor/archify/locales/ko.json': 'b7f2be52c61e4ced665ea62bb0670b4c2615a6c706127246a44bbcffdf65f8be',
                     '.agents/skills/codebase-wiki/vendor/archify/locales/manifest.json': '9a377676b5d16f97a6a1f9326aadbb447321e9ceb5744718181796ce3dcce0d8',
                     '.agents/skills/codebase-wiki/vendor/archify/locales/zh-CN.json': '83d870452e9ff3459a3cae88be6900d9a98b268e6cfba94b608a7c10f484e485',
                     '.agents/skills/codebase-wiki/vendor/archify/locales/zh-TW.json': '0db367aec82cf92b08d4335d5ed021480801f7ae79b1e2c1a0c79b27d4eafb2e',
                     '.agents/skills/codebase-wiki/vendor/archify/migrations/workflow-v2.mjs': '0eec02057b8490afca9b093de5ea6e636c7fad2361cd28a04cf2f3e4b6197434',
                     '.agents/skills/codebase-wiki/vendor/archify/package.json': '8b4afe00581e6c08965c9dfc51fab8689989060663209f95c73cb2ab6d36e214',
                     '.agents/skills/codebase-wiki/vendor/archify/recipes/scenarios.mjs': '1e93ba15d0782be535251bfb406cf8cc056291d84d77d33ca9dca01df743528f',
                     '.agents/skills/codebase-wiki/vendor/archify/references/architecture-layout-repair.md': '6c90caa232c004fa43b8770c745b83672919deaf8909f2592a3ad5fcd4031953',
                     '.agents/skills/codebase-wiki/vendor/archify/references/authoring-contract.md': 'c7c9918ee28e213defd4cb504f0440ae366a8db4665938d2a0db0b62da565901',
                     '.agents/skills/codebase-wiki/vendor/archify/references/authoring-defaults.md': '11a2c60b31cb8a4bc19e83ff2e8351c1b5af93cfa091512e6d053a13288eaf6c',
                     '.agents/skills/codebase-wiki/vendor/archify/references/brand-marks.md': 'd6e1a6ceafd07e48f27caf01655ea642365a5416ed0543b4022ca62750b58f0f',
                     '.agents/skills/codebase-wiki/vendor/archify/references/delivery-contract.md': '0e283a418871a19c7adcc493c461ae6180e9b233f14ad95a19a9c15e109d2415',
                     '.agents/skills/codebase-wiki/vendor/archify/references/explainer-authoring.md': '722c126f05192da499f75468e9c1b3001daa4a844894ebf45a854b6687a4af18',
                     '.agents/skills/codebase-wiki/vendor/archify/references/repository-authoring.md': 'c1648fc0c1b85a3a9bfbf3a8919dfa741ff0b5a55ea310d1fcacbf6ee837e139',
                     '.agents/skills/codebase-wiki/vendor/archify/references/update-awareness.md': '16b437a47790fda48f0e74f6aa053715fb06b6e8cd1ba994d1c01ffefa12a76b',
                     '.agents/skills/codebase-wiki/vendor/archify/references/viewer-runtime.md': '7d35ef52a8f47e77e8ec827cea7c71219bf1aafa53b5ef72ad4f1e1437f882a4',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/grid.mjs': 'f6de99c32436feed3378b0ddef516bb4732ff27a89c543b50635d4d14a15a55a',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/labels.mjs': '3a0066a987d8ad20121d0f7261d8bcfd3659443a335ea5e47938e7779ae12d31',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/render-architecture.mjs': '50bf6f0748446ba99c4236e29e2e39755d5a2b8894fb598f104f7b3107063ca3',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/routing.mjs': '908ddaf85caaa2d5d4a17c0544489ad9500614914c64a1d2ee2b96c4cc9ad4b3',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/class/README.md': '33074161e184a98dbb2b65d0ee308779b216a3c97dda4dfaa2bd6e2fb2e9f526',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/class/render-class.mjs': 'e4943c1e91062aba7c72715e4887165f03908de03a1c99dc71f296bb0d1214cf',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/README.md': '3e9c8368e5aab1e686817745628d6da6e584b5009973ae1ee8e4fbea1f324ba5',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/dataflow-compiler.mjs': 'e27a9b69876927b7285ce14569d22b92e32e8173fd953184ac13a8a02408e257',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/joint-label-routing.mjs': '8d1fd73d0d6055f6c551dcbc7ea3b01e4b801216c3101b2246e4172a564beea8',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/label-capacity.mjs': '187af128f09630e512931b22bb301115d2a4d72c925cf02d3fc4736fb1846cb9',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/render-dataflow.mjs': 'befc8bdacd86c07dd0b65a4b9635632a1246dd8dae7cb98dcf6d31dde361da2c',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/README.md': '2dce4b5da474d2b1f4190d34f5f3b625e2a479460da8ee89b8dbe0481e9245f4',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/grid.mjs': '1aa4644d8ef13fdebe5adf48377c0755222a0288f6cc487faf052d7957a78a32',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/render-erd.mjs': 'ed180a39c00bec377bde0c48c8af798bb93e97d0cf006dd321a9ba14d5c50d7e',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/explainer/render-explainer.mjs': 'a646f6e5450bfcde6bd0aac23487d0f9d7feb947b307079f9a6f2df27087fe93',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/lifecycle/README.md': '42aa4d37721661d1f59babb7e6467d910c7569d8573add2679c04942f5ebd72a',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/lifecycle/render-lifecycle.mjs': 'b700af01fa3848d7dfdf492b9efaccc7b384e6ad509a75bf9ac9af2038e4efc6',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/sequence/README.md': 'd93cdf05140ae60f8a5df495da5cd5c9dc492f2338760c53626f3943454d00b3',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/sequence/render-sequence.mjs': '249689c4de5636bf7d746a04b3369f5576b91f76ea533502b313f943da4a8a95',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/atomic-output.mjs': '3e0031540454442120046a54c53c39e56feb231264fa2a3ad25ac53523d4e58a',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/automatic-labels.mjs': '3f3b63cd9cfd242968a739ca703291d7788567ec5699b5e7d6a11a4079e15917',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/brand-marks.mjs': '87436fa956c98dc9bbabf826d5f254587c1b3e7a829883f4098e04c62f4b5345',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/cli.mjs': '9df5e6efb3dddc50b72d0daf3ca9d2b611bab31c5f1076f6769bd94999c5688c',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/desktop-readability.mjs': '55ee7aba702d7883a08b6e54b39b00d5a17918a0c6bcf0c0fea19034f4de8990',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/diagnostics.mjs': '4635119e65f77f28f0a81c038642c7d7de318ba9400073f37decd59df258dcd6',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/engineering-profiles.mjs': '7e99f9d5423f66cc9ab6224da56dc2d5aa6c6faec29178034794e9db6b5b2889',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/generated-brand-marks.mjs': '0f157d229c12df6f53763a3b88684baa5803a52484c49c4d34ec40b8743beea2',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/generated-validators.mjs': 'f9e6d4f4ef5c5ab98013563c7ea1d27d58c67111832bd4167989dc0c88405181',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/geometry.mjs': '818f6c000595f11a915cce2f73b5deb1a82ececf6c578a22bee70099988ea7a5',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/i18n.mjs': '1e6601157babd70c455dcddc93868f4665e56e7e723708d95dcc791dd1b636b9',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/layout-report.mjs': '979da7226c5080cb16fb352236d5705cc79c06c15d0a3550b95963af02c63b6e',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/legend.mjs': 'c33fcb54cc5aa60d788154036daa165f85d2e06d28aa9f1d4a73705fa278de70',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/node-card-style.mjs': '80a0d473b936ee198e73cb89addd43a6344fb81da94f9fc88c53ae759cbf748d',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/output-path.mjs': '7422139101abd93493918898a97bed06f2212bfd411d3514cd229b6d57a3797e',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/owned-temp-directory.mjs': 'fb94515f8cd4b6b28799a7367745235822e2169534b8200791600ce7c3953a0e',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/path-semantics.mjs': '4ef002af9061c06634a07de6d199fd7d13e6c50561c792fd018118bf3e065f52',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/portable-path.mjs': '26130cbcdae9b9f082486aeb5feec9c5fe57905d2ed8e30c8081b9710e2e8ac3',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/repository-evidence.mjs': 'd1e14f82ba07eb4df9fb0986b4d0c02110d1eaa05a4454f33e92bd1e5dfdc8d3',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/repository-location.mjs': '344044d8240a093919894bd63278652bd01b3717c5b49fb174a6f77bea28b839',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/route-quality.mjs': 'c9cb9aae3a1623667f0490ba755bbc0ba57e5957e7ea56379d872eb1f2bb2090',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/sidecar-path.mjs': 'c23cac8bcc265a74e2920c58d0968d1ffa06c1328bdd9cfd07755d4df2f22974',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/spatial-grid.mjs': 'e728bf6a729972f95ae09e368ea370490d10ff94d49debe2fab2e9bac923ee1a',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/svg-path-analysis.mjs': '4c498ef5ba090a2d658c2ce3d80145f4cc63da9462f547b621206250096957c5',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/text-fit.mjs': 'ebd499072ef4fe31c9aabf45a01c204a9c2c142d45f087c3240673f90f477038',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/utils.mjs': 'd0e8692b8acdc6993578c5d4aeb67065effdf5bf4cf2cd127bf561c677af38f5',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/validator.mjs': 'f5cf5b9aa3623a456e9a07f0c5f08fe09a0a67d3ba356e32937c3287c75c3bc9',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/timeline/README.md': '377cb185f8ddfca2a0349d122e736a6fc832d5c8e0555039f0e0bcc4f5038c86',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/timeline/render-timeline.mjs': '125fc65b2cd2ac725a3ad655f4dcb8f14e158e21d04af72924839830181e294c',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/tree/README.md': 'c1afbcb94e026910987199776d76896b58b7947db2f94d90d1da608e44ca9a35',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/tree/render-tree.mjs': '4e2ba7d4a3f567760c3801e7439bd18fa28acfe51e581479bd56ad549e240b68',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/waterfall/README.md': '13afed9d91d02bdabea0b920c23cd6ee851a42e53d30e80042e2aee4f845ecd0',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/waterfall/render-waterfall.mjs': 'df95d32ef3b790c9b830f5e7a5741d71ae14b9f602d65db84bc60235a74d3290',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/README.md': 'd6f13218145cf373fafa6005eb718c1564a424b486253048b11d242c33c445aa',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/render-workflow.mjs': '304df0df006c44ab01ad534f34cb48cbe163f7ed2e7e2e8490dfee88827d3aba',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-compiler.mjs': 'a84fa7570341166e9190892b4ab9bd5fd1ac63290cc9ec5a48dcaaf8a4183a3f',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-migration-geometry.mjs': '47729f32eae163c05c249cc0a663949fae745a9c74fe9548c83eb361b31e285a',
                     '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-placement-repair.mjs': '3ee6e83c3a5279e1af2b06db39fd39c3348264b2daa159a94cda3e1d8de5ed7c',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/README.md': 'dcb6e86f3d1591004c669764ec62558bd01384c2e9155bb82d8a3be1c3842e05',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/architecture.schema.json': 'aef992b585a18a4016b8207254fe43a6227b0d45322a1ba95e0f69a80fc8f8c1',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/class.schema.json': '0ecfb9948563166c4f23df784d618ddd93f003ee61402a9349c5f63b0284ff2a',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/common.schema.json': '3bb6bde1122ebc1d47f73cf12400015baa0c7e5650e5780b0e89773d7ead4def',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/dataflow.schema.json': 'f01b2faafa5fd6e300f6b5045eeca70f70226552411180442d6e528dd45172f1',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/erd.schema.json': '83aef0349f3cd415a00da4ed30c7864056dc9599627e004e6b7168ad4149ebc8',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/explainer.schema.json': '9fc54042927602b1c37dd130061989f7d9a90718888ad75943275be2fd7d1371',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/lifecycle.schema.json': '151befae29a68833ba26e7848769e89ab9dc71fc5bba234a91a62307338cfa49',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/sequence.schema.json': '97af565f8b6d8fbd4b5be40ddb52f4943accab2cf4f386d695e800d367dd4f89',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/timeline.schema.json': '4a657251d454bde44ef4697c960fe7503eeb4db4e50f9540c7e2d54046dd0769',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/tree.schema.json': '65c794a1f522ce336afe787bd59adb63a81f57a5bba3ac266f2bae5c3a07b8c3',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/waterfall.schema.json': '7c3000534b491ce86b96ace528e9bd5a453ba3d14294a724da3ece4bd83b51f6',
                     '.agents/skills/codebase-wiki/vendor/archify/schemas/workflow.schema.json': 'e13a1ce3b841376c8c6f6b9cb8152f8c0c7d70a77a2960fecdfe9025de83dc25',
                     '.agents/skills/codebase-wiki/vendor/archify/scripts/check-render-output.mjs': 'dcfb6c8eccd08bd7ce4b9fc1928cd4c3a6794b49a512e0afa1aea87e1e332195',
                     '.agents/skills/codebase-wiki/vendor/archify/scripts/check-update.mjs': 'a1ed8be99a484d81964c9d66938f813fb3726690aace3e982e777ea8bca5ebbc',
                     '.agents/skills/codebase-wiki/vendor/archify/scripts/delivery-update-child.mjs': 'ec231c992ab9b548c735698f209cb350d4b137aad2a5e8cb1374e692b6b38064',
                     '.agents/skills/codebase-wiki/vendor/archify/scripts/render-examples.mjs': 'c2c99c4153cf21f0526cf3f041c1d81716017be182d404173f8961fa494e8c8c',
                     '.agents/skills/codebase-wiki/vendor/archify/scripts/update-contract.mjs': 'b6eb5e18ebea770c0a0c2cf2ba45d122d85abe61e94b9a5426602a9f84910b31',
                     '.agents/skills/codebase-wiki/vendor/archify/skill-release.json': '1ea25551e0359e547267d40e83812ffd1a7bdf7398826b65f2a2fcf1a11ba596',
                     '.agents/skills/merge-reviewer/SKILL.md': 'c3c58b490d50783d8aee0049cf2cb6c2345aa3e02b2128cd333b08cecf5f9b81',
                     '.agents/skills/merge-reviewer/VERSION': '3b2234b65d3aa488b122baba61669c187293385c0c348b8c80a775459ccea55e',
                     '.agents/skills/merge-reviewer/agents/openai.yaml': '66e231642ecfc1a94232e894c5935b21bfcc607650c8e6413740def641cfd104',
                     '.agents/skills/merge-reviewer/capabilities.json': '33790445834cebeadbc69b9ca84ee0f8ac1a71cfaef7393b927cc25890292149',
                     '.agents/skills/merge-reviewer/references/authoring.md': '7ebf2e1b43813fdc5574397f9a0351863c9543f3137c0bc06fca2b43cde79111',
                     '.agents/skills/merge-reviewer/references/contract-boundaries-v1.md': '6239cc9d2bb2f760f34f6df403aa10947e8c0a5bbb09849f2124f716f05bc061',
                     '.agents/skills/merge-reviewer/references/contract-boundaries.md': 'bf0d6cd60ce242f0955bcde694c836022f32f8f09cb85d2acc03793a74f4a0b9',
                     '.agents/skills/merge-reviewer/references/dependency-review.md': '9a3103b76aa796f9c184d8d17982c8529e5f66c7f8363cc3fc006756b4cdde77',
                     '.agents/skills/merge-reviewer/references/paging-workflow.md': '6415ff3f262e81153b725b083e1a0f9b81abfd17cb47aee5f299eab970d11461',
                     '.agents/skills/merge-reviewer/references/report-style.md': '55dd6cf690c8a07eca8351d5ac53053b31612cde5c4305e88d7a19d54a580565',
                     '.agents/skills/merge-reviewer/references/review-rules.md': '395decd126bc44e9ec91ea921deae2e5a1ad1d24205434e66e637e3c404b1d55',
                     '.agents/skills/merge-reviewer/references/runtime-controls.md': '1958e9533c34e3fbf054613a621f9d3a6752ba19b2f6ca08aacb5897c88531c1',
                     '.agents/skills/merge-reviewer/references/session-workflow.md': '4bc1c82e2ab59aaa69701c0c44abacc8c350d4fbe27ac7c88827bf64a94869f3',
                     '.agents/skills/merge-reviewer/references/usage.md': 'f0594e83ae4fd811e711e8ec462a94e1e599042e9aa2ca6a13c136adf39858c4',
                     '.agents/skills/merge-reviewer/references/workspace-review.md': '5ec4661c2dfd786a89b9efce785f9e742e646cd44d5162390b7371bdeb0e6023',
                     '.agents/skills/merge-reviewer/scripts/contract_boundary.py': '5dda86b6a17f0120594ef6a77bf8a0e8d68fd358e707a3752e44cd2f5ebf7785',
                     '.agents/skills/merge-reviewer/scripts/dependency_formats.py': 'ae885fe1b5c3efd506c43d79fc5965f0ae7591e6291178603cc60f2282f2c113',
                     '.agents/skills/merge-reviewer/scripts/dependency_gradle.py': '0be12e1b037b36c57f2d6b27aa994a93d4ee4422cec59f6536fd403f6f496997',
                     '.agents/skills/merge-reviewer/scripts/dependency_locks.py': '9bc5c8a7dc56ae2826db6898068ce821898c6ace2ea69c37634ec9eec8e3f1a3',
                     '.agents/skills/merge-reviewer/scripts/dependency_maven.py': '7c334376437db097d794dc6cff387c86f0671d49d00af1464bd624f7e7fb52dc',
                     '.agents/skills/merge-reviewer/scripts/dependency_npm.py': 'ad1b3768d8d9b46ed0cb190fe4af7daf20b554fd6491265356df32bcac279ac6',
                     '.agents/skills/merge-reviewer/scripts/dependency_nuget.py': '9435b224113b4ef44dfe1ad639c1482b28a761615f7e97c5871c669bef46f8bb',
                     '.agents/skills/merge-reviewer/scripts/dependency_public.py': 'dac97ca7bca62433f6b3f4597aa0ce979e7a897e3d36c69d0a2e7baed2e1d4e0',
                     '.agents/skills/merge-reviewer/scripts/dependency_versions.py': '9b33df08c6ba2167092cae4c4377830b650c41972970c67b480ec1f37f1fe6ff',
                     '.agents/skills/merge-reviewer/scripts/dependency_web_cli.py': 'fc0fe25f148674ee5c839425d9bb75393b92be0c50628d2b545ee15a298cd838',
                     '.agents/skills/merge-reviewer/scripts/git_network_lease.py': '374185d44956222824b89d92d73c03cfad6f9b1c433bb4a94e255a7dd97b7bec',
                     '.agents/skills/merge-reviewer/scripts/git_review_context.py': 'b8e4b0fa08c946533e30ce051c0236c9dd55d284d10e664f80585464d50ee2c1',
                     '.agents/skills/merge-reviewer/scripts/merge_parent_coverage.py': '6d692d41b19fed8d98c92e74c0024901155117b5e1bf254cd55275396bf028d8',
                     '.agents/skills/merge-reviewer/scripts/repair-workflow-lease-native.cs': 'ca180515c08e6195ffdb94320b65621326dc8e1f1e9d08af1541548d7857c53f',
                     '.agents/skills/merge-reviewer/scripts/report_publication.py': '6718678adfb1e836086e0fc12114b985c54208d8df353f140b0456d5ae60f921',
                     '.agents/skills/merge-reviewer/scripts/report_receipt.py': 'dd5a38bde66441b03cb9527286337b79c1134af0da1a863c7d946dad1447255c',
                     '.agents/skills/merge-reviewer/scripts/review_author_operation.py': '5cdba1616a81e0bf6ab71088316ef6f53ce8b1e4f637de0bb09522bef9d2017e',
                     '.agents/skills/merge-reviewer/scripts/review_authoring.py': '324ae781270e71b99cd89db6a8dd42db7d7384e269dbe893021874d4c31a1d93',
                     '.agents/skills/merge-reviewer/scripts/review_checkpoint.py': 'ff3644b39e467308b2d321cb14a6aec4a0fd4e6469a4c36e523dff21181ae8ef',
                     '.agents/skills/merge-reviewer/scripts/review_content.py': '2c6889484c3b5602f4d109e17b62f6be167a6d25d8d181d3f9e0b466a2c657a4',
                     '.agents/skills/merge-reviewer/scripts/review_coordinator.py': '7b5c2f2132eb4b356ce202361c4a07bca053aabb7dd5e55c54a5c9bf13bb4c27',
                     '.agents/skills/merge-reviewer/scripts/review_coverage.py': '3cfd8432bc9dcf757829a1233c234d00a86ac9ec2fd9378f67d9e3e2cd138e32',
                     '.agents/skills/merge-reviewer/scripts/review_dependencies.py': '2d4cfdf02388ffcdf9a186f1405bd3c733fa4ef1c90ef1eb3b7a8943a1e44f37',
                     '.agents/skills/merge-reviewer/scripts/review_diagnostics.py': 'e5c48d89fe80b26f05ea0988fad12841ad16adb65c63658fd804d861fa297703',
                     '.agents/skills/merge-reviewer/scripts/review_finding.py': 'b6c1f999dc5979f09465140b8d759ae254ae32756755a51cd138f03e358e8920',
                     '.agents/skills/merge-reviewer/scripts/review_flow.py': '72115b9d36c68363cfb60a1395d2f9d3992db7bd103939dc5ef9f0211b84239d',
                     '.agents/skills/merge-reviewer/scripts/review_hunks.py': 'a676613b871e825536f040a765f9c6787d6f27e6f20b8f85d64a0b0a183e20b8',
                     '.agents/skills/merge-reviewer/scripts/review_manifest_recovery.py': '17797b2971ad310eea344ef85c36933c8773fc5e397943aecefeba28fcf17e8b',
                     '.agents/skills/merge-reviewer/scripts/review_operation_schema.py': '54c57172518f636e60353d4180cc413c6026d5e8173c0d1ed9ff56e085e2c01a',
                     '.agents/skills/merge-reviewer/scripts/review_outcomes.py': 'c39e78bf2dd5d777fb83b210e89c279d1bb3570d33ae69ace94ad87f214e03b8',
                     '.agents/skills/merge-reviewer/scripts/review_paging.py': '50f477ac9a413e0706f0bd4925159afdd4e718c48d3617316a637a6555dcaa7a',
                     '.agents/skills/merge-reviewer/scripts/review_policy.py': '75994a43edca85100af5062d1da69adc71c3be233f0210e64fa9c0556b4ef57e',
                     '.agents/skills/merge-reviewer/scripts/review_projection.py': 'be324c2e40bd153551d2a9c24a182eae3eb38c4a6011a32a2774ee83869bca8c',
                     '.agents/skills/merge-reviewer/scripts/review_report.py': 'd4bc4bbcbc8439425ebae172d57872e5e642a3dba175b2ed6902c91cfb5a3f0f',
                     '.agents/skills/merge-reviewer/scripts/review_runtime.py': '4690a58ce65ac70e13db1dc9b2391322aa3b1e78f6f91804d1e7d1b14f8d3ba5',
                     '.agents/skills/merge-reviewer/scripts/review_search.py': '55347a057937950892852bde644b5d3778c9882fac6aa3a27335e1c8e9dbc2c6',
                     '.agents/skills/merge-reviewer/scripts/review_session.py': '11411ad1bd9fb89485d1c1d8a389b6a315d164ba37835662560a376d3e3fa291',
                     '.agents/skills/merge-reviewer/scripts/review_validation.py': '74906a08abd0dd39351c54821e4868f2b47d9b7d5b9115538e27ea283be20d55',
                     '.agents/skills/merge-reviewer/scripts/review_views.py': '8bc0ed257f1ce38b3d10b85c4444bf42391fb2b23f267aeadc3e3eb10cd33497',
                     '.agents/skills/merge-reviewer/scripts/review_web.py': '181c4ff2c17535e2176180b9de8506f80c940235222a80f9d0aee155138bd4c9',
                     '.agents/skills/merge-reviewer/scripts/review_workspace.py': 'b15d734b3a65975192b911353c43cf5b496ea40a72c71b88d0b7f410e961099f',
                     '.agents/skills/merge-reviewer/scripts/windows-lease-process.cs': 'fc3ec2b804295150b825aa1ce1ef03799d5e1dda17ab8cd0d96d7a5031508ae7',
                     '.agents/skills/merge-reviewer/scripts/windows-local-lease.cs': 'a6d5fc292d730bff9c7f4b36ad8a7e5eaaa43c58ce9124c636ed5b140ca1ab0b',
                     '.agents/skills/merge-reviewer/scripts/windows-local-lease.ps1': '82bab331d3fc26ef537c59bc97d1670e193ab61f0f2c20eb40989e42878dcc0f',
                     '.agents/skills/merge-reviewer/scripts/windows_local_lease.py': '7b6a8d45245044f767ca2fc04d9ebdb3855be9d0515007d78afca3ca8b8c325d',
                     '.agents/skills/merge-reviewer/scripts/workspace_report.py': 'a90c13055edc9b36ececf48ece32684e0be66fad91375e8c92f82b44c2a67632',
                     '.agents/skills/output-style/SKILL.md': '81242c4ade01f2fe1dba1a83cdacfb3eae9225da71d414b57f383454141452c9',
                     '.agents/skills/output-style/agents/openai.yaml': 'e12a71c6a619ca42cb29bf553959c83ee428cc3e0224e9c3890394a0a4c7c3a3',
                     '.agents/skills/output-style/references/examples.md': 'dd4ef423b59527199e5edb4de75fb0fba4e43d12704bf6d0cfa9c3dffa51c61a',
                     '.agents/skills/release-reviewer/SKILL.md': 'd600a1fed772d6106fc17f22443a834e9fc72b43b379add819a18544079cd3a7',
                     '.agents/skills/release-reviewer/VERSION': '355a2e14f6a7f2cb387d9d3b75a3550980d020ee1d005b139b62290c1645068a',
                     '.agents/skills/release-reviewer/agents/openai.yaml': '942fe9ffa49d82c5ad1380d0cd960f0d37467c8bcea99f99fde67bbe1b2acfee',
                     '.agents/skills/release-reviewer/references/evidence-workflow.md': 'c2c12b4e84cab5c445c641a5aba9c108709a79b294f28499d8d40a40db456fd0',
                     '.agents/skills/release-reviewer/references/fast-session.md': 'd3a1e7e72de26be43658a7e7022d95ed9f1cca86e8f0e5c4a048db506cb1d7d2',
                     '.agents/skills/release-reviewer/references/group-review.md': '7cbde2721a05af396a955d335fc26025a07cd8e6afc9546cc7b844ea06c0b91b',
                     '.agents/skills/release-reviewer/references/report-style.md': '4234adaa275f000632407140dc8a5c04a57e8eb1c75d62fab61ade239a35aacc',
                     '.agents/skills/release-reviewer/references/resource-checks.md': 'f95a45a24cf1187abba56146a46654db11054f8de44a780169b6246a6dd2e93a',
                     '.agents/skills/release-reviewer/references/review-examples.md': '4b52716742db6e8ddcf9f6abeb0e7132c7a3505f917955b923db4dab9d1bfd11',
                     '.agents/skills/release-reviewer/references/review-extensions.md': 'c1fc2875748ec20c176d2afe37c5e6fa7fd76021608546e133aef70f1d1ff1bb',
                     '.agents/skills/release-reviewer/references/review-rules.md': '61b36f1d04f4c6bea480c817dca8e053e762d5b62d3a23dad1594dd2abe6f7e4',
                     '.agents/skills/release-reviewer/references/runtime-controls.md': '0faca777276ae0b47eab941c2472f5c3be0971db3c65d81df8c748c63ba8bbf1',
                     '.agents/skills/release-reviewer/references/session-details.md': '4cbc07d44edc2c7e302affa4eabc38bf5926fcd307d905a44ad9410fd605109b',
                     '.agents/skills/release-reviewer/references/session-workflow.md': '4f5be844a5199339bdf5fd46750c1defe73539db51a22f9bdd6b2b8d9d62e59e',
                     '.agents/skills/release-reviewer/release-capabilities.json': '8fc329db2e2cd94251eb2ad6e046c23913f9f0a794f94fb64dc7ead70e6f3c43',
                     '.agents/skills/release-reviewer/scripts/chain_review.py': '7819d6742c7f5f8ee4f437e9741dd02f70ece93fb86e7a2080077c10317b86ea',
                     '.agents/skills/release-reviewer/scripts/coverage_policy.py': 'cc036e79496c88e018befceb407205d75b7cb4bafda71911af2959842982b2d1',
                     '.agents/skills/release-reviewer/scripts/evidence.py': '8a4bac32deace08db0c9c9150368d8bc2094fb023465a94bc7c03fa9db453c73',
                     '.agents/skills/release-reviewer/scripts/frozen_evidence.py': 'df8a10dbb0b713822be89e7c3c79d1f9a307afec101f929065293a8c08af4eb6',
                     '.agents/skills/release-reviewer/scripts/git_network_lease.py': '84422b5739531a674f6b8fb761b9769eb08dbc2ef9e7ca3b8a4acf85a9858f51',
                     '.agents/skills/release-reviewer/scripts/git_review_context.py': '64ccc40000207e4016b46c87f9a99542d0955a29fd4268181e88bab3dbc6fdd7',
                     '.agents/skills/release-reviewer/scripts/git_support.py': '4d453afb7bfe9ca1bafad1d2e41ad7c5a6d9c83f64b15841be203b7c56411638',
                     '.agents/skills/release-reviewer/scripts/group_context.py': 'dad6acceeaed516a5adf8722e74d8c0febfe597402236fb6ce3b68fbaaf2cd3f',
                     '.agents/skills/release-reviewer/scripts/merge_parent_coverage.py': '74bd4f88ce9732cf412381d52f7678f235347a278eb08b0677eec8c947980a4f',
                     '.agents/skills/release-reviewer/scripts/release_candidates.py': '9c37a73cb47cf272916914e3cdce3535bd5848968919cef94d6fd6a49d8a3687',
                     '.agents/skills/release-reviewer/scripts/release_report.py': '39f8039e395fd0961c30213d15e85aec44e781f348872f8746c6ded64bed0b38',
                     '.agents/skills/release-reviewer/scripts/repair-workflow-lease-native.cs': 'ca180515c08e6195ffdb94320b65621326dc8e1f1e9d08af1541548d7857c53f',
                     '.agents/skills/release-reviewer/scripts/resource_rules.py': '0f6b950f3314233bc927bed98fa6c4fde31da9c72b46aed031414457c077ea4b',
                     '.agents/skills/release-reviewer/scripts/review_coordinator.py': 'ebc0231c3c3510c340e3fa866c011728b75fd16442e57909288fb1acbebfbe7e',
                     '.agents/skills/release-reviewer/scripts/review_flow.py': '222fab498da0b22e3af07095e2d9cbb3cc5fa7d81a189427d3154e1dd9528ce6',
                     '.agents/skills/release-reviewer/scripts/review_history.py': '6b5646198b4b571b58a221728eb67ebd9d3685ae9e428a9c40a61c0defa9e58c',
                     '.agents/skills/release-reviewer/scripts/review_paging.py': '7547c3692a8eca3e253c5077ad2363d401b77c3f580751dde89e66d523238a51',
                     '.agents/skills/release-reviewer/scripts/review_readonly.py': 'c4c34062e04df454bcaac93a49694a9720180a353211657d253b0a023309fea8',
                     '.agents/skills/release-reviewer/scripts/review_redaction.py': '46afcd3c6fcb81105d6ef5fbf96dd33a526d9657e508e93cff535303a83b2e4c',
                     '.agents/skills/release-reviewer/scripts/review_runtime.py': 'fb8fcfcdec361518816ba8d76041ab31230a148ba6853bed82ec185833d93cbb',
                     '.agents/skills/release-reviewer/scripts/review_session.py': '8c5ffbad1eff994e72fed6801e7f775496828ffc963a65e7903ceb8ec615d38b',
                     '.agents/skills/release-reviewer/scripts/review_sync_refs.py': '694dd0d3d5037e5d2652cfe4d0e747f7fa5168164170e0ac4c86aff6bc158ead',
                     '.agents/skills/release-reviewer/scripts/review_worklist.py': 'df4b3bb3538e8ac5f23c3613e9ccfb0b0570b1466bbeb8360c1465332fb71e88',
                     '.agents/skills/release-reviewer/scripts/rollout_review.py': '64e726edbf63b70f0f186cd230a44a60eb29cce8e59e1b9e7639a7a4847d959a',
                     '.agents/skills/release-reviewer/scripts/windows-lease-process.cs': 'fc3ec2b804295150b825aa1ce1ef03799d5e1dda17ab8cd0d96d7a5031508ae7',
                     '.agents/skills/release-reviewer/scripts/windows-local-lease.cs': 'a6d5fc292d730bff9c7f4b36ad8a7e5eaaa43c58ce9124c636ed5b140ca1ab0b',
                     '.agents/skills/release-reviewer/scripts/windows-local-lease.ps1': '82bab331d3fc26ef537c59bc97d1670e193ab61f0f2c20eb40989e42878dcc0f',
                     '.agents/skills/release-reviewer/scripts/windows_local_lease.py': '7b6a8d45245044f767ca2fc04d9ebdb3855be9d0515007d78afca3ca8b8c325d',
                     '.agents/skills/security-reviewer/SKILL.md': '29e3875b127a82b4faa82ddccef6e861b7b2d09c83d52dda7f8dd72dd6e966cf',
                     '.agents/skills/security-reviewer/VERSION': 'e9dd8507f4bf0c6f42458e41aea833ad0bd3f6127272335eee9bf4d58541ed67',
                     '.agents/skills/security-reviewer/agents/openai.yaml': 'a7c353973e0dc135eec9790985a24c1ef0fb649e4cafcc433804ce264f6f0075',
                     '.agents/skills/security-reviewer/references/draft.md': 'e0cb89cbe4b1af23a25bee47ddc60966b79568c80652bbe68de7e4b48f46e96b',
                     '.agents/skills/security-reviewer/references/review.md': '46933980697517383471307ad65c4e24412ea43a3754118b72692a378cee209a',
                     '.agents/skills/security-reviewer/references/session.md': 'edc2306ff3f45f20c61b4f024f7895d4c4f19ef93edd6e7d9567f10855e7c7a5',
                     '.agents/skills/security-reviewer/scripts/evidence.py': '07b54636d8fc24c2d82dda22c1194d52655d11079ab51a62e176c8af222fc17e',
                     '.agents/skills/security-reviewer/scripts/report.py': '8fdb72145b38ae3f8c2eb6f76dee83fa3b9544f9d6ec825f1ff5083b0054e81f',
                     '.agents/skills/security-reviewer/scripts/review_session.py': '2d7797fe263e4bb7b5287e519562e36da1ea9a8e1d8f935cb95f098a58b12d0b',
                     '.agents/skills/wk-build/SKILL.md': '38a190603448bd08f41a8e2dbaa1d2a8339022a23b29d550e7f82f8736401e7a',
                     '.agents/skills/wk-goal/SKILL.md': 'f47bffa368fca6ccbd439ad7d6b82541da969bd6aaf67e0d7e4bb88a90518d30',
                     '.agents/skills/wk-plan/SKILL.md': 'a8825660a00c7ea88f0af3e52666066dccbc1e35edbef55896d5abe2a4d7689b',
                     '.agents/skills/wk-project/SKILL.md': 'd424139d0eac06aa65b8a6581ccc5ef824544511cbe573fdb637526990addca5',
                     '.agents/skills/wk-verify/SKILL.md': 'bf52cf08d3baaab36412bd531dda12517a358e41ce634a1a48638922ae2b0518',
                     '_bmad/_licenses/LICENSE': 'e24aa0eac38f8ccfe4a27854741efa48825c5c52518edb5ab7b2730b5fb24f6f',
                     '_bmad/_licenses/TRADEMARK.md': 'a0faa2e51f1e3434731239dbaf447a8a67d02c21d70e393d05fd8d35a8cb0648',
                     '_bmad/_workflowkit_wheels/jinja2-3.1.6-py3-none-any.whl': '85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67',
                     '_bmad/_workflowkit_wheels/markupsafe-3.0.3-py3-none-any.whl': '3216189a34a734835937300bb1ed0c7f0da925cc32c1dc8c1398001c9caf177a',
                     '_bmad/_workflowkit_wheels/pyyaml-6.0.5-py3-none-any.whl': '457b3ea3d6a57cf9db436c2cbac1a5aabd40d21e8cf4cee795638bdda0a17c04',
                     '_bmad/config.toml': '5b1ba8bcb71725d4f2e4c5331f39502bfa944e4e2f0c9f34b194685c7ea29d9b',
                     '_bmad/custom/.gitignore': '973b03a33f142c22cf9b65be285bebadd85790b6b55be04637d2f8c716f58fab',
                     '_bmad/method/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                     '_bmad/method/scripts/spec_lint.py': '633778fdd3901320573633e203beaae7ea19708c471a0095428b204782dd0b08',
                     '_bmad/method/scripts/tickets.py': '5d29d13c9f117a7fc1da0473f73083d8090820a4797122f41f93c7d9791b4e27',
                     '_bmad/render/.gitignore': '240a3e0d37d2e86b614063f5347eb02d4f99ca6c254de6b82871ff8d95532a7d',
                     '_bmad/scripts/bmod_utils.py': 'dc9d53277fa3ad48626a75b3ce47eed67384d0c127da1fed0ff235187cd7ea0e',
                     '_bmad/scripts/config_utils.py': 'b49145a92b17429db6f849d3570fcb4e916b781b076cd68671ca46f577e292bb',
                     '_bmad/scripts/detect_env.py': '13fe4dc3aaaaa6559b67dc1a7796e18ed6e622abe2a98dd66347a2c882eb7edf',
                     '_bmad/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                     '_bmad/scripts/knowledge.py': '5f727246a9d01e3c00318c94d37f013455b9be6af88635435007aad7c84e37df',
                     '_bmad/scripts/list_templates.py': '5ad9164ed396fc8382a67ea3f86ea5d7737db5cfcd86a3dfe73692441899ff84',
                     '_bmad/scripts/render_skill.py': 'e9f598afb5284f217d3f4a69927d14f41e9f61235a6fffdfe28661e66adf0988',
                     '_bmad/scripts/resolve_config.py': '52ddd2699d2777f3250bafddcb8eb1979b64ca2b23e908ccfe7fda31e5ca682f',
                     '_bmad/scripts/resolve_customization.py': '272a16082e13e69fb63e78895c5459a7e0a5244809af8092cbf4a76000567a73',
                     '_bmad/scripts/roster.py': '1694c771f564b248e2e7d981b53509f68529598f4bb0b2c21552a62aa6dc5e1f',
                     '_bmad/scripts/setup_check.py': '5e47a7255e7a478d335f0b41a130bf6adec2482f9f6662467ea478cb27530121'},
           'overlays': {'archify-no-hardlink': {'added': {},
                                                'replaced': {'.agents/skills/codebase-wiki/scripts/wiki-visualize.py': {'overlay_sha256': 'a22e56513d2283988e37eb41be3c6adeb4c6b9dbf04f3147ab95c0389e51153c',
                                                                                                                        'upstream_sha256': '278e2b392306145f92bef4994c01cefca7379be1eafdd040cb5a68aa3a291029'},
                                                             '.agents/skills/codebase-wiki/vendor/archify-manifest.json': {'overlay_sha256': '980418e6284e6e434fd7b9c69105c394d7710f4f06f204f74df843d299358b38',
                                                                                                                           'upstream_sha256': '15c1b258d6958b964d4bf41f87e596e79ff5751cb438173c6b4f95bbad519509'},
                                                             '.agents/skills/codebase-wiki/vendor/archify/bin/archify.mjs': {'overlay_sha256': '175906c2287e86667ea7b23c829d2beecf8d62c920cabdc81579ee1cd8395206',
                                                                                                                             'upstream_sha256': '3cebcee3fa339e3b98deacae8cb9a5570525e003d8823368d304d904ba9ceecd'},
                                                             '.agents/skills/codebase-wiki/vendor/archify/bin/finalize.mjs': {'overlay_sha256': '8eb3fbe4724962e1bd02a9e47a54315c87697167f99500fad49cd8ac65886f64',
                                                                                                                              'upstream_sha256': '766e053afaeaca8045b8a0558f50cb6b685dfe21cb9d00e7776d407d6db364e8'},
                                                             '.agents/skills/codebase-wiki/vendor/archify/bin/visual-check.mjs': {'overlay_sha256': '394ef7f4a5aa64592395c12f3dcbf5013f3961a5074cd8ce00e5c2a05e208469',
                                                                                                                                  'upstream_sha256': 'b921fb7fbd826b487d6560324a75c933e26df24970bf5f992809b41c18c9b14f'},
                                                             '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/atomic-output.mjs': {'overlay_sha256': '3e0031540454442120046a54c53c39e56feb231264fa2a3ad25ac53523d4e58a',
                                                                                                                                                'upstream_sha256': 'f804d66d1801ac2dadc9d0a4c334645cfbb7a8cd1a7de112ddfb952c056a580b'}}},
                        'bmad-runner': {'added': {},
                                        'replaced': {'.agents/skills/bmad-advanced-elicitation/SKILL.md': {'overlay_sha256': '0d584d6933ec65f8984fb4abb9671c3afae0d4004dbfd0f0f2f93a8eb054e9b7',
                                                                                                           'upstream_sha256': '83aad05206e027c60aed38b415e97056ee3fcd0be6518e044b5ca17d67d323f2'},
                                                     '.agents/skills/bmad-agent-analyst/SKILL.md': {'overlay_sha256': '89bc01b877057876b20522db2240865e4c3dcdc66f81b101ddaec27eccf50164',
                                                                                                    'upstream_sha256': '7b29244c04fc6b84bf1377289b993fbb68717709bb2b854bd6f4ac3975bdb20f'},
                                                     '.agents/skills/bmad-agent-architect/SKILL.md': {'overlay_sha256': 'cc9555ae77df7526ff286e4bbc4bf9199bfbdeb421b2f38a7f336635c1905623',
                                                                                                      'upstream_sha256': '9c243be8a96635932ca4f8488810d3c7a77f7a66414365df4309e7a3e662f100'},
                                                     '.agents/skills/bmad-agent-dev/SKILL.md': {'overlay_sha256': 'e7fadeaa37852880b89f1f193452eabeab60ac2b61d669d7b1f970509f752002',
                                                                                                'upstream_sha256': 'b31cd392a5d4d5cdd09de8e77cce23aecbdc3c317a1ffe354a363bb82001d113'},
                                                     '.agents/skills/bmad-agent-dev/workflow.md': {'overlay_sha256': '718b132142ac09a86fc9f11ce3bb42390167bf5a55e9498141e91f225896afca',
                                                                                                   'upstream_sha256': 'b334676c40ead5540954153965f46c2858e37dbef59829d00d8ca9d42af58922'},
                                                     '.agents/skills/bmad-agent-pm/SKILL.md': {'overlay_sha256': '15a55fc47385c8811a73e38a0ef86c69d2de3d1c861049d05eedd11ba2937819',
                                                                                               'upstream_sha256': '077ea8f0dccce9d069357cf41b2174444a30bb20d0714edec21ad5e43f5cd787'},
                                                     '.agents/skills/bmad-agent-po/SKILL.md': {'overlay_sha256': '187f9606aa7b6443b6842edb73c5eab0284418ac94d7256761ec7804553b4c4b',
                                                                                               'upstream_sha256': 'ff41c8a09db7551358b629aa37b99a995d9dfc360f18fd93fb3f2d636ba1a5c2'},
                                                     '.agents/skills/bmad-agent-po/references/spec.md': {'overlay_sha256': '0342ca8148976b047443423aa3f7ff308cf928572288f5114ba19319e080aeda',
                                                                                                         'upstream_sha256': 'bac4b42d8af1265e7dc2053783d8a75d89f06f19967875d88f9428b05d2dd8ba'},
                                                     '.agents/skills/bmad-agent-po/references/store-setup.md': {'overlay_sha256': 'dd80c510dd9cbed6f50002b61bf71f2c1165823533860749dbbd6b75fb445890',
                                                                                                                'upstream_sha256': '8985d0eb10b11d22e58ea48685cae9f3bc3895934c4c41f7ec8d9193cd6ff453'},
                                                     '.agents/skills/bmad-agent-po/references/ticket.md': {'overlay_sha256': 'd535f4ebde32970ee0b038b1e949fc83458f52c4affdf2fb7627bde4e366c27d',
                                                                                                           'upstream_sha256': 'ea546d65a62e0c4eba069c16ff182e9665a3bb5fc90cb709509cb14d7d914fa7'},
                                                     '.agents/skills/bmad-agent-po/workflow.md': {'overlay_sha256': '11a26318947873b1fc630cbf0f59032b49c4508786963baa744c5e6074320c70',
                                                                                                  'upstream_sha256': 'dbcae4eca2507789b9ceaf7d6c5b9fe4f2714534ee485f339184c5cb7e3483cb'},
                                                     '.agents/skills/bmad-agent-ux-designer/SKILL.md': {'overlay_sha256': '13c47cd222881a05fa8be21593ca95f561ef78270e09140df05f497eb7f2ba4a',
                                                                                                        'upstream_sha256': '87186b9315843cdd1889a1bbf8d2a3592860669532aedf441f138d6b4b40be83'},
                                                     '.agents/skills/bmad-brainstorming/SKILL.md': {'overlay_sha256': 'f9dc4aad323a9c67b0cd46b9813a152e7e1e671cf8d82f7b6ba11ae45a6a7369',
                                                                                                    'upstream_sha256': '2efacf8c287cbd845d2047276536bcf12c227d94a2b40b1a6ef8b29a938ea7f0'},
                                                     '.agents/skills/bmad-brainstorming/references/converge.md': {'overlay_sha256': '9316e20f2aceea9e56a86fbc7b2178048a036deacbd25aeba664e99e30aca897',
                                                                                                                  'upstream_sha256': '64d4c18c9311270433d09c3d7f72749c6df3b8a980be3c57072f458054b82725'},
                                                     '.agents/skills/bmad-brainstorming/references/finalize.md': {'overlay_sha256': 'f463a9022bded9a99bc5bf7a6a07a61d349c2b4c3e635db2e726d7b66bfc0897',
                                                                                                                  'upstream_sha256': 'adaeeca2b8b3ca1e07029d5df4e86183b66602eb70b96cacf60ed8dfbaf36cc3'},
                                                     '.agents/skills/bmad-brainstorming/references/headless.md': {'overlay_sha256': 'd649e210db8c7a0bdbd42735b947bc5059c50bfed42dfc5b51abcc6210711ac2',
                                                                                                                  'upstream_sha256': '3b3d228e16702e7f4411c470061ebfd9a883c589a57da64a7e1ff1f773bc46af'},
                                                     '.agents/skills/bmad-brainstorming/references/in-chat-techniques.md': {'overlay_sha256': '540485fe300024e22e36dc08b1b71b6116ead28c31b79dc38d2552a18e23757e',
                                                                                                                            'upstream_sha256': '6a9565befd3d7790cd43c0afc8650e8237c568d6ff286f097a0974c4345ec440'},
                                                     '.agents/skills/bmad-brainstorming/references/mode-autonomous.md': {'overlay_sha256': '80ec2843e6c2090f65994af2c36c59df6d15ca12a34377e7e27d9b1c9fe48039',
                                                                                                                         'upstream_sha256': '723f5e9c342dba34f9a5c1d50b504e0335febaa754f3f124d22b30c4df87355e'},
                                                     '.agents/skills/bmad-build-auto/SKILL.md': {'overlay_sha256': 'cab3cc8a54e8cc55e4d012f1e4198dfeef78c18eae8455bf9d6e34a6969d63d6',
                                                                                                 'upstream_sha256': 'efba56c42577484a2c01a70de8d80836ecbfa25bcafa521b2989ad3c856b4c7a'},
                                                     '.agents/skills/bmad-build-auto/step-01-clarify-and-route.md': {'overlay_sha256': '3e49b0aad565c04531c18eb4a20a49316f5c930d7ed42f8a9a32a2d2dba45556',
                                                                                                                     'upstream_sha256': '128ac7616257bb67d9dcecc1727e271c1af0061222909e0162529cf0150f92bf'},
                                                     '.agents/skills/bmad-build-auto/workflow.md': {'overlay_sha256': '6d958740af03bb95f5d88f41d33850e4b280d4b73ccebbfd444a91dd2b556763',
                                                                                                    'upstream_sha256': '57cd48e442ae2a9ed92d9a64361dc870ed90168911583c86166eb9a89ea9c4c5'},
                                                     '.agents/skills/bmad-build/SKILL.md': {'overlay_sha256': 'c0b221c93536e1ba45de134e60a794db0ca7db138a2a26a020fc570f32de7df3',
                                                                                            'upstream_sha256': '0c410608584f2dec3d30dc3e0a7c695c9ff52b36f2d1ee7c03d0e77940e7434d'},
                                                     '.agents/skills/bmad-build/step-01-clarify-and-route.md': {'overlay_sha256': '076f2f6d5b286d4aa1cc00d3fc3c0991ad23761c2da12b5af7fb44c1bad25ad8',
                                                                                                                'upstream_sha256': 'e6afa01687e5586120dac79a4254215be9dbf60139c4c0ea4e3775d993c71e8d'},
                                                     '.agents/skills/bmad-code-review/SKILL.md': {'overlay_sha256': '23bd02f03743ad81da5326fece346b371580abf8114e9c5f377d226b8ffde1bd',
                                                                                                  'upstream_sha256': 'a52f75fa13d94ac99b1cd419c0ffba31697c778031439820a5ac9f801e8dc88a'},
                                                     '.agents/skills/bmad-code-review/step-01-gather-context.md': {'overlay_sha256': '9af810073f7a969eeda593dabf353986805636d5340acb5844331fd315ad3eaa',
                                                                                                                   'upstream_sha256': 'c01635ecfa08bedefa91d61cca274f19cb186a858beb88bc8d73e0a06cd9106d'},
                                                     '.agents/skills/bmad-customize/SKILL.md': {'overlay_sha256': '240d536d5f84f9be628ebb36b7b3e23ae03603d9da0d5cbc3c4658509fac6c43',
                                                                                                'upstream_sha256': 'ef0d8a0361ecc8ebdac371fa54a05304302da0b0d9719d49217a2033f74fc979'},
                                                     '.agents/skills/bmad-customize/help/customization.md': {'overlay_sha256': '150970a6195a76e5e7c262991df5525676d6000922632857502cb42200110c86',
                                                                                                             'upstream_sha256': '201b8ad3198ddc601bf015f91091a401a7aaab9146255db6675df67dcefe7d2c'},
                                                     '.agents/skills/bmad-customize/references/central-and-rules.md': {'overlay_sha256': 'a6732ea16f64ebca511475e687974c7d5f07fbce5de48483d7b139ce54d5702f',
                                                                                                                       'upstream_sha256': 'fa2243466f706706f5b88e61e525b35b80126688d03cfd157f56d42581ee750a'},
                                                     '.agents/skills/bmad-customize/references/document-templates.md': {'overlay_sha256': 'cb93631b5d1172be9e30f3af982649f309f1b32a5686702329a09d983665ba66',
                                                                                                                        'upstream_sha256': '4d2ff3051549b8717681021ef61df93f7db5d4bf0890bb60b49f9594b5faaff3'},
                                                     '.agents/skills/bmad-deep-recon/SKILL.md': {'overlay_sha256': 'd617c7f2d85b0cb0d5bb41deba5f2e894459ec2718f4cf009c842962be1ee2bb',
                                                                                                 'upstream_sha256': 'c9907ca4fbe08806610968fa89c2d4f50236ef67e9936523b4c49d8b71b380f7'},
                                                     '.agents/skills/bmad-deep-recon/references/codebase.md': {'overlay_sha256': '9d3f07da083eec5b54a4356c9974007dbfef68b1552b8dcd28e2bb7f70a5db83',
                                                                                                               'upstream_sha256': 'a2bb082acca2414ed8dd07d922d80045e455a217a340e02cb2bb69c04b863820'},
                                                     '.agents/skills/bmad-deep-recon/references/draft.md': {'overlay_sha256': 'fef2f65ae96cfa0fbb735dc663adebf2f1193a8080059c47c75d00d6888fb2bd',
                                                                                                            'upstream_sha256': '83f6d15529d047ed87a47f550042c863422402eeff6ac9f428d0c0aa35f16b27'},
                                                     '.agents/skills/bmad-deep-recon/references/finalize.md': {'overlay_sha256': 'd29584a8efe4031bba6a5db4494f9682f07c0712d1101d796f2213d180a70ad0',
                                                                                                               'upstream_sha256': 'c5958d52db6d7d5793a53f5dac5fe18e3489fdae0dad73538d94240a0d43a96a'},
                                                     '.agents/skills/bmad-deep-recon/references/html-briefing.md': {'overlay_sha256': '3b2aed1f29d725d40f65c0231faafc70ba576e17acb10df0ccfd95952a63af65',
                                                                                                                    'upstream_sha256': '03975c16a13d99ce7fa10fc314605d54ebc8a4ad4a84777768e197100eafbd74'},
                                                     '.agents/skills/bmad-deep-recon/references/lifecycle.md': {'overlay_sha256': 'd3ddfdc1d4a0270e5a85d85c7b0466fd19ef72c4867169b0415a5e70357c4065',
                                                                                                                'upstream_sha256': 'c4bc5dae475a7aaa3e32d1003c44cb9cce9a7d05b86074e28dcb944d9d87fcf0'},
                                                     '.agents/skills/bmad-deep-recon/references/process.md': {'overlay_sha256': '43775d2a11f7380bbae401b9853d84144aaf2bfc7f437835fe38f9081a1f0ae2',
                                                                                                              'upstream_sha256': 'da4b4634cd1bde8a9a9e20bee895cee2bdb7b01d3e67f09be81af2f074b71bc9'},
                                                     '.agents/skills/bmad-deep-recon/references/run.md': {'overlay_sha256': '88d5c807a37d979cd469e668f8407f1db061443a1e3c31a8f93d3385bb1cfe44',
                                                                                                          'upstream_sha256': '764d4844aabd6116733c1d00ae1ebf1a9ead892110a44b815ff200aa45b20df2'},
                                                     '.agents/skills/bmad-deep-recon/references/synthesis.md': {'overlay_sha256': '5ff19f5b5e8555b736c62fae9ab71b8735480bfab9fdd2ff1bac21f0170cd5e4',
                                                                                                                'upstream_sha256': '78208a591e6774f05fd87f6a4c990e3c34f819103a052a08331917df8108fda1'},
                                                     '.agents/skills/bmad-facilitate/SKILL.md': {'overlay_sha256': 'e3ac6fadf1ce49a965b5dd2974557c0b5d389f25e8420748448e54df7ecde6f1',
                                                                                                 'upstream_sha256': 'b21a7576b55bbdaac84d0fe84ae7791aecd1016d947d782ca08f3053e097913d'},
                                                     '.agents/skills/bmad-facilitate/assets/template-document-template.md': {'overlay_sha256': '4a895a5679fbfd69240c048ee3be0751a3cfeca6c75774c16ac689ce22de271b',
                                                                                                                             'upstream_sha256': '503eda95cf3758c842690fbdeb1c63457cc7290c519fa63bd697bd2bfba27607'},
                                                     '.agents/skills/bmad-facilitate/help/facilitate.md': {'overlay_sha256': 'b5b588d180613cc986144665081c701cd91d428361f41994d3b75825c5013ac9',
                                                                                                           'upstream_sha256': '84bd4ffd42bb11ad60aabc62a8a08c21320da0f445d11f46858eaf8761e490cc'},
                                                     '.agents/skills/bmad-forge-idea/SKILL.md': {'overlay_sha256': '707d0a1853dcaa0469f759c118a60e36bf9b6f2c265e7a37409cc28608f9ae5b',
                                                                                                 'upstream_sha256': '2f528be1a4daa8eac119f51ad72baa0d938c1bb67d11933e574486505f56362f'},
                                                     '.agents/skills/bmad-ingest/SKILL.md': {'overlay_sha256': '38252e83a56b81210c203a42e6aceeddc5cf4776e08034dd3c8e4390a9168f7c',
                                                                                             'upstream_sha256': 'c9c1c25318622be84909821f42bd5562ba706ef8aedc97da0936726427cc8142'},
                                                     '.agents/skills/bmad-party-mode/SKILL.md': {'overlay_sha256': 'b3744ad9a3aece716f8a15e186b65d516077aa8c74f77e3af3701e11cc3dc9cc',
                                                                                                 'upstream_sha256': 'db930073bedd4abf07477fe186854c091bbf367668feff89f031bac120d704ea'},
                                                     '.agents/skills/bmad-party-mode/references/create-party.md': {'overlay_sha256': '8f4ae6f618bc885b8ef0c27e3b3e5e92001ea3a9742b1ce4f71f807ad2abe16d',
                                                                                                                   'upstream_sha256': '296242239cf5a2ce7f98fc4645121f50dc0049cdf36bcd96061adbf19f3ee22a'},
                                                     '.agents/skills/bmad-party-mode/references/party-memory.md': {'overlay_sha256': '02063394bfb3f1d8a7a43e77262d109b87eaa86530e6487e87db11f6871d0869',
                                                                                                                   'upstream_sha256': '41d2d5068a025bb9ffbe42ea698e9baa8ccfdf2cd9679c951dbeaf6bab91b2ba'},
                                                     '.agents/skills/bmad-project-context/SKILL.md': {'overlay_sha256': 'a1d426ccfdc6a589d511f16ebb95bcd0e85172cae86a8d6137cf0cd53dd18960',
                                                                                                      'upstream_sha256': '0c6a3a4d0ef9498bb7298cfc45939321e8666aaaa3cbf848615f4612c55f2d9e'},
                                                     '.agents/skills/bmad-qa-generate-e2e-tests/SKILL.md': {'overlay_sha256': '7ffa87548242079270acf0ccdd978aafd2930e70bf7e23ede3720a4ed1334109',
                                                                                                            'upstream_sha256': '9f7dda0cead99ec5da496e858a951fc883ce46b6f331e3c5c046e3e7cbd0c0cd'},
                                                     '.agents/skills/bmad-qa-generate-e2e-tests/workflow.md': {'overlay_sha256': 'f8e4306f9a8ee19a97ef5d501b970de334f87422f7046fc417cd633640200a8d',
                                                                                                               'upstream_sha256': 'fd8183a7ffc832ca061edda1f48938146286432f781113f553a00083079542a6'},
                                                     '.agents/skills/bmad-retrospective/SKILL.md': {'overlay_sha256': '5ad3e706d1f243302cd809e78b9f440cea3e4e158b7fdf4a5af79ce1cc703ec2',
                                                                                                    'upstream_sha256': '5fdd8abc1d9d08ef7966a7ec54fa22eebe035ade4385eeb5ba06d914376d5d68'},
                                                     '.agents/skills/bmad-retrospective/references/evidence-gathering.md': {'overlay_sha256': '76747ffe5cc3408da055cb87a2006de14b6bb3c619c713176c4a5b6cac5c6882',
                                                                                                                            'upstream_sha256': '1ca6a332049da4b83387f9b716baf45928d091d9c6649f6622a63de66f13affb'},
                                                     '.agents/skills/bmad-retrospective/workflow.md': {'overlay_sha256': '397d0eb97c80599b380dae8e2e4d4253310b8eab8a3179ae4802764b2d3a0f77',
                                                                                                       'upstream_sha256': 'b61d950b4f28987f5eaa8d79001ddec6b7ea025341d26054a2e10120db8b1350'},
                                                     '.agents/skills/bmad-review/SKILL.md': {'overlay_sha256': '86db5554acf07ac4006de4f2b20bf0d563e9327b6494484ecdff7bfb974e74cd',
                                                                                             'upstream_sha256': '6da5ec20031502bd390fe071b9cdf8aa728c7c8e82731fb7c0dc9b7e69eb3cbf'},
                                                     '.agents/skills/bmad-shard-pro/SKILL.md': {'overlay_sha256': 'cfe98707092b4040c969002e8857d77d8c7146098f9840c07c6b0214af9af86d',
                                                                                                'upstream_sha256': '900eb03018a2b0266a489942f0681a54c106ec00f5d0dac9353e55d462a1d5ea'},
                                                     '.agents/skills/bmad-shard-pro/help/shard-pro.md': {'overlay_sha256': '12e7cb873bd5bd79dd4129e69406f71f4494278283594cd7a1a6014e7735cd30',
                                                                                                         'upstream_sha256': 'cc9293a8a0436eb014902a7ae3b5dc04ba55fd58dc871c70d75a2f41983ce35d'},
                                                     '.agents/skills/bmad-shard-pro/references/update.md': {'overlay_sha256': '39a2b705569f4d79b93d599be84080e26cc4d57dc22f732b758631329e07422c',
                                                                                                            'upstream_sha256': '0e96812e3f51488bc83eee26cc30783a44c2a2abdde411cc5b9ccefa93d760a6'},
                                                     '.agents/skills/bmad-walkthrough/SKILL.md': {'overlay_sha256': '15a002f975441bbd57ce6f6dd458729955ebb9c2bd603b74954919690557e1e2',
                                                                                                  'upstream_sha256': '31c915af7d63faea30124d550cefc0f0e0cfb5a45bbd414cccf7f96bc20f7c47'},
                                                     '.agents/skills/bmad/SKILL.md': {'overlay_sha256': '87e6fc3434193aa91c9a245ba8f41fded10bd540b3c7bf169478211effb69165',
                                                                                      'upstream_sha256': '5bd2e85072c7ba7d841587a89e4f37a9a59e3aec97e64f9f9f1730795cf4adc3'},
                                                     '.agents/skills/bmad/references/help.md': {'overlay_sha256': '54c4e5c153d09dcbc69aabeafce10bf6fa9025ef5b88372934180c3de7fe329f',
                                                                                                'upstream_sha256': '7d506536ca1e19e883edfdc74c6896f9e25714e7953130af137c697f03d1e384'},
                                                     '.agents/skills/bmad/references/initiative.md': {'overlay_sha256': '214b71394a689a0519c26c1ad10086ec34df1f3a22e8e960ff82d72df77ae7ab',
                                                                                                      'upstream_sha256': '30afeaec32b521ea8d71b565dea21531f2ae4e91ce257228a29099f063014dfa'},
                                                     '.agents/skills/bmad/references/migrate.md': {'overlay_sha256': '423e90111d159e8b4416c615eaeb1f50ca158a9d54a20d06758f335eb639013e',
                                                                                                   'upstream_sha256': '47977d1af052fffa4270c1bec59f44637ccffe99fdddf5e4efb0ffcfc00ce090'},
                                                     '.agents/skills/bmad/references/setup.md': {'overlay_sha256': 'f06566105352cb886232bee48096a6f511f72c9d6620d151f7c22c1bb92609e0',
                                                                                                 'upstream_sha256': 'dcd4899d51ea73a6a8f6a74c18de9767200c7b5a1831c2b06409b1b7954ee290'},
                                                     '.agents/skills/bmad/references/tutorial.md': {'overlay_sha256': 'e963b5ed2b982bbb5ecc0d9261cce9200c46e9b1a2f72195717586e7db9649f3',
                                                                                                    'upstream_sha256': 'b4f4133d9ff9eb3273844b1ef78aec3122e48e72b81e8f1b70682ac20cb1e52d'},
                                                     '.agents/skills/bmod-method/doc-templates/template-arch-epic.md': {'overlay_sha256': 'e91b1075021c15fe4f52940c0cc16d5e65124c8b3606a7e8323c574b8981ae97',
                                                                                                                        'upstream_sha256': '1580c916f3dcf1c18702787d71eb19105ed3aa1941dca6461a6e61862705e72f'},
                                                     '.agents/skills/bmod-method/doc-templates/template-decision-record.md': {'overlay_sha256': 'c574d37e00fc040d19ab49ec4d05f302ef6a789d1e531ecc2daa2119aece1f79',
                                                                                                                              'upstream_sha256': '274abf4209ed5d533f7c0ad1a32b8f61921bf6de300dd0d227b55a2df5b26961'},
                                                     '.agents/skills/bmod-method/doc-templates/template-prd-epic.md': {'overlay_sha256': '11b3fbb13f62c63141b053fb573243f815ae4e5ba819e7fdc60a3fbea0113063',
                                                                                                                       'upstream_sha256': '8f54e2f63061ddf5104d3c4ccae4a52549915327285f9a5254f6f68a7c40e40d'},
                                                     '.agents/skills/bmod-method/doc-templates/template-prd-program.md': {'overlay_sha256': '086d64f255004326cc2ff2245771d098adacdbab5519c23b87048a691bb01ca2',
                                                                                                                          'upstream_sha256': 'a15e23ed4bfb74a62c8ed6bce55cc4aeabdeb468943dee3a367d215579c66e9c'},
                                                     '.agents/skills/bmod-method/doc-templates/template-prd.md': {'overlay_sha256': '7646ca1c8d03d4270770a4884b0a22860287b4863e7e1d9479c28229ee9aee54',
                                                                                                                  'upstream_sha256': '3332a73aa1fe6d98eb877f8e1cbde07926bc0a22612d252b3312128c1f650871'},
                                                     '.agents/skills/bmod-method/doc-templates/template-srs.md': {'overlay_sha256': 'c07749564c5a21bc795ef6d344c88e60babc22bf9abbbd7baf12000ddd06bc89',
                                                                                                                  'upstream_sha256': 'fde32797c6d63318dd7e8407cbf487b734c9d87bbf63ecee031fba9d130b0386'},
                                                     '.agents/skills/bmod-method/doc-templates/template-ux-epic.md': {'overlay_sha256': '15c65a6879f5c224989dc9e1961ff3ab984efd0b4dec9d1c082bc44806f56d6a',
                                                                                                                      'upstream_sha256': '70d4ef96f3325603e0dc87cfeba271712c006faac66f105c1298be208ef2e656'},
                                                     '.agents/skills/bmod-method/help/routing.toml': {'overlay_sha256': 'fc32cd8f92002b79b6b99ae589032079b76798f136490a086947dfc930a48d08',
                                                                                                      'upstream_sha256': '6391aa01f35c239439b959f6c9bf800ddc1c063d24ece4a7a3316bb4f38bc5d4'}}},
                        'codebase-wiki': {'added': {},
                                          'replaced': {'.agents/skills/codebase-wiki/SKILL.md': {'overlay_sha256': '9ee38deea04c2403ab0d9c6af7aa810cc49720da5c3d33f11dddae28f5ea82b4',
                                                                                                 'upstream_sha256': 'e3e08f4b5b4ca444869a271f105269fd588a2fa073356946bb569bb38b599cbc'}}}},
           'payloadSha256': '1a569b1a9777cec6ecebff5194cb276dab7e1112fccc36c881bea5c6a301baf4',
           'profileHashes': {'group-instructions.md': 'a0d87d69442db3fa64918792fbc9f6672a988c86e03e929eedbd8c7612cd43ee',
                             'legacy-cleanup.md': 'ab8ff42786a77c18dc0d530225f19d8c16a1f900f77b72b867595fcc1d75ac28',
                             'profile.md': '7d8ce36e5c57191f266a3a35794e8360939472405e147bad5b837e9470f08722'},
           'skills': ['bmad',
                      'bmad-advanced-elicitation',
                      'bmad-agent-analyst',
                      'bmad-agent-architect',
                      'bmad-agent-dev',
                      'bmad-agent-pm',
                      'bmad-agent-po',
                      'bmad-agent-ux-designer',
                      'bmad-brainstorming',
                      'bmad-build',
                      'bmad-build-auto',
                      'bmad-code-review',
                      'bmad-customize',
                      'bmad-deep-recon',
                      'bmad-facilitate',
                      'bmad-forge-idea',
                      'bmad-ingest',
                      'bmad-party-mode',
                      'bmad-project-context',
                      'bmad-qa-generate-e2e-tests',
                      'bmad-retrospective',
                      'bmad-review',
                      'bmad-shard-pro',
                      'bmad-walkthrough',
                      'bmod-core-tools',
                      'bmod-method',
                      'codebase-wiki',
                      'merge-reviewer',
                      'output-style',
                      'release-reviewer',
                      'security-reviewer',
                      'wk-build',
                      'wk-goal',
                      'wk-plan',
                      'wk-project',
                      'wk-verify'],
           'variants': {'external': {'agentBlockSha256': '38d84b06fec51350af88bd3490aaee0bcbe83f23d644d0b0efede772cc3f9ec9',
                                     'capabilities': ['adr',
                                                      'archaeology',
                                                      'audit',
                                                      'functional-exploration',
                                                      'ingest',
                                                      'lint',
                                                      'merge-repo',
                                                      'query',
                                                      'release-review',
                                                      'security-review',
                                                      'synthesis',
                                                      'visualize'],
                                     'files': {'.agents/gitlab-workspace-kit/group-instructions.md': 'a0d87d69442db3fa64918792fbc9f6672a988c86e03e929eedbd8c7612cd43ee',
                                               '.agents/gitlab-workspace-kit/legacy-cleanup.md': 'ab8ff42786a77c18dc0d530225f19d8c16a1f900f77b72b867595fcc1d75ac28',
                                               '.agents/gitlab-workspace-kit/profile.md': '7d8ce36e5c57191f266a3a35794e8360939472405e147bad5b837e9470f08722',
                                               '.agents/gitlab-workspace-kit/references/bmad-entrypoints.json': 'da97342a19cd2cbd01b02dc6c653d6d8c8441fb1534835c08e6cb123d4863d0c',
                                               '.agents/gitlab-workspace-kit/references/bmad-execution.md': 'ea07f47bcefc8fbf20b0076c4c6dc627281fd7501a64184cb26c25a23cf4aabe',
                                               '.agents/gitlab-workspace-kit/references/review-launch.md': '1d41e6e4678a3fc10598d35c65e45f8cb7891716b03b4c1cc22cdf2a154823c3',
                                               '.agents/gitlab-workspace-kit/references/reviewer-execution.md': '1dffbd31a1f4fb75eb90cf81ba0b846960e1ec5bed0224a7d1761002e3e95593',
                                               '.agents/gitlab-workspace-kit/references/workflow-group.md': '7581d754a8e6735716c48ec13ab61c4068ce81d56ee9b3a7d508457d2093aab0',
                                               '.agents/gitlab-workspace-kit/references/workflow-repository.md': '2a73d1487c3efbb78487d5874465361eabfe592dfb81430a45f9d00d24b15d80',
                                               '.agents/gitlab-workspace-kit/review_launch.py': '7fa04df2a94c0ba474e3a3c270b190188dd383687b92480c25479dc4e674b51b',
                                               '.agents/gitlab-workspace-kit/run.py': '90e479f198f331cb007c96701656e188dc9f8a25a1bfaea73f5fc7bc4ba154c7',
                                               '.agents/gitlab-workspace-kit/runner-capabilities.json': 'ac948e93316136a9d0cca4ed1212d76d166278ed5816234977cebf05da7da27d',
                                               '.agents/skills/codebase-wiki/SKILL.md': '9ee38deea04c2403ab0d9c6af7aa810cc49720da5c3d33f11dddae28f5ea82b4',
                                               '.agents/skills/codebase-wiki/VERSION': '179a5390966e85c2071a87c1b31de13df67460665196f6529f8c4986842f81e5',
                                               '.agents/skills/codebase-wiki/agents/openai.yaml': '9271764c5926e0b6bdbdb6dc3c85b993239457af0fd8afb1bf5d4eb5ff69f16f',
                                               '.agents/skills/codebase-wiki/assets/adr-template.md': '997ef0b94714ec9f4f55eb76c5b8f90f1b8a662e12f6e0d003c1ed8bf7abac76',
                                               '.agents/skills/codebase-wiki/assets/architecture-template.md': '08989136ce9397b67a20e42da1dbc19087e5e0af56f1d6fae2d40f691e00de6f',
                                               '.agents/skills/codebase-wiki/assets/business-process-template.md': '53ab7f3ffdbf2be82ca91e40b002368d2540831cd0220e600dd79b50bb98fac3',
                                               '.agents/skills/codebase-wiki/assets/business-requirement-template.md': '836f1ebef48394332042215fb93936011df339d577b5bdf2c9313402aef4fbb5',
                                               '.agents/skills/codebase-wiki/assets/business-rule-template.md': 'd96d6350067d39325e5157713fad7cb01cb679e1b59686138bc695ca4cd73351',
                                               '.agents/skills/codebase-wiki/assets/code-audit-template.md': '30fdb37c64cf1993315ef970e73ae722ef6cb8ec4981a2c4f5449f22ad062340',
                                               '.agents/skills/codebase-wiki/assets/dependency-template.md': 'a8a0938561f73b2d4c219078f19f3e073892f8ba037b5ac8ac54877e465fef6c',
                                               '.agents/skills/codebase-wiki/assets/entity-template.md': '3b5fb91091cfabae861f7eb392a7fafd1c99881f0f81041641b4ec026e0d8a81',
                                               '.agents/skills/codebase-wiki/assets/index-template.md': '9e3cda87423d6b864a1c6a3fc17d6c62c3496df83f3cb559af350cdbed1a2ab7',
                                               '.agents/skills/codebase-wiki/assets/log-template.md': 'c972b51bd8960efbae76fd22b803c341f18ad5589eef336d828d1d37d531472e',
                                               '.agents/skills/codebase-wiki/assets/module-template.md': '143f3ddc4940701781bbfe50a33038937e538691924acc824cec02e1b98ec435',
                                               '.agents/skills/codebase-wiki/assets/overview-template.md': '82326001b3909f49eecfb477c65f9b33535c5bdc2c7958014f03a8a152481ccb',
                                               '.agents/skills/codebase-wiki/assets/pattern-template.md': 'd67e94285fc7f12b2840194762358f8b105e9a1c3319a5624bcfbb619cfc9594',
                                               '.agents/skills/codebase-wiki/assets/project-function-catalog-template.md': '8d7814175101eda405d599de0a53f7b2edc7f27f839c7d6853dfc9d955604d35',
                                               '.agents/skills/codebase-wiki/assets/synthesis-template.md': '45bb257325b139ffe54f2094f13cd364dd5ee96a535434462b5a8d0b199aebbf',
                                               '.agents/skills/codebase-wiki/assets/target-agents-block.md': 'fffd323ff097f56cff42569c3a583abc5834ac61e619c68116acdcf39402168f',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/architecture/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/decisions/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/dependencies/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/entities/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/guides/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/index.md': '86343caab1719ffae12c8e5d90ad49dbab4b9061aabce8c3b419d9346e46eef1',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/log.md': '8f4d65c7c434ca6882fbe0a499cf16447b45adf7e343d8e0a91ccef964a9e4d4',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/modules/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/overview.md': '75bb18d2cd3c907f52ce3659ddd8c453dceb3308d99641e178facef42faa146b',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/patterns/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/processes/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/requirements/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/rules/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                               '.agents/skills/codebase-wiki/assets/wiki-starter/synthesis/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                               '.agents/skills/codebase-wiki/bin/tgrep-manifest.json': '7e33ba32fd52af6c6ea03f3023d4487d79a7d2823c7e63e3232ca3c0737b6f69',
                                               '.agents/skills/codebase-wiki/bin/windows-x64/LICENSE.txt': '968a3f0abba37c91bc9d62164072c706d07db794e38b804cf1fa519d90d3547c',
                                               '.agents/skills/codebase-wiki/bin/windows-x64/tgrep.exe': '9b90e4446e2cbf05e1da086547501e35d7b32f0f6d5f687548cf270b07fbd9d7',
                                               '.agents/skills/codebase-wiki/capabilities.json': 'fc61c7accb20fe6e0354933d04b636642078c9a7b00c9abd2c5fb1fd90986a3a',
                                               '.agents/skills/codebase-wiki/references/adr-workflow.md': '24c21d699fc1463c9a285fa5db1fa159a7d89b2b9f3277b52433ffb948a9644d',
                                               '.agents/skills/codebase-wiki/references/code-archaeology-workflow.md': 'c511f7c9fe41bcbfb20255c5089f5808f1e524e9e5d0d52a0a5e2caca89e7b22',
                                               '.agents/skills/codebase-wiki/references/code-audit-workflow.md': '9bef581dd0bc308290d74e1a6d711f60c6a3fdbbc45fce7aa6824e7755f35c83',
                                               '.agents/skills/codebase-wiki/references/follow-up-actions.md': '5a2ba02d617b9564cdd3b086188984f0a28bfbcf05684108597eafa3afa70c82',
                                               '.agents/skills/codebase-wiki/references/framework-maintenance.md': 'bbe3f935e423e8cb1dc709f1c5545683964e4788719237b8fe0238985931799d',
                                               '.agents/skills/codebase-wiki/references/frontmatter-spec.md': 'e7cc98ac570ac970ad81a5df73ec418c9d24f7997061fd87b0bd1c54c04d568e',
                                               '.agents/skills/codebase-wiki/references/functional-exploration-workflow.md': '92c329bcda0c4b33be6d91a189af7960d100892fd033637248f49ddf78ddb93a',
                                               '.agents/skills/codebase-wiki/references/hooks-specification.md': '00831172e2d8ec47cdc7290bcebc7ff8dd2fbf2ee6adb82e8e0d5c9bd8d1e9f4',
                                               '.agents/skills/codebase-wiki/references/ingest-workflow.md': '36c6510d8d44bc0616f4c42ddbfef115077109bf8587fb44814a12bdbd38221b',
                                               '.agents/skills/codebase-wiki/references/install-workflow.md': '9055f2635b05cf634f2b57bc2aabbd8a00db77f01ce159af7cb32019f9179a1f',
                                               '.agents/skills/codebase-wiki/references/intent-routing.md': '5397e36f7a3ac894834ed1b41bf9ee3f12191e952aa8753c3039e779b1d690ab',
                                               '.agents/skills/codebase-wiki/references/lint-checklist.md': 'df4ad401ca80defdd942e77be7a46775c299538cdfb5f38f164c6387cf19a7b1',
                                               '.agents/skills/codebase-wiki/references/log-operations.md': 'cb6515a4f541a687d59a5be5bc2cc74c256680cfc5d1cef4a0c151402589e1d1',
                                               '.agents/skills/codebase-wiki/references/page-types.md': '0f1291deec1baa754ea515d2658e63755535698bf3612f0e56b07b46379818f8',
                                               '.agents/skills/codebase-wiki/references/query-workflow.md': '398ac7d90864a4af6a0fdc2a1f1dae848f09f56bda38325cbacd1e20dba0d9f3',
                                               '.agents/skills/codebase-wiki/references/resource-safety.md': '08c30065346a7e5f1bc3152a791b046295cf5c93a69ff6c2e8a5b8e3a7906e05',
                                               '.agents/skills/codebase-wiki/references/source-discovery-workflow.md': '59f206a3bdb5a4a7aa5f7ea0d05c7e5209d90c6f2857dbac634d10ff1ae55126',
                                               '.agents/skills/codebase-wiki/references/synthesis-workflow.md': '9c90da619f8fc1f269b6a89b7bc62d2a7a4cda6043614b327a95efefd65507cc',
                                               '.agents/skills/codebase-wiki/references/visualization-workflow.md': '953c733ef3853557fb8060457811cd789df73ecdb199234995f52f35851459e9',
                                               '.agents/skills/codebase-wiki/scripts/adapter_checks.py': 'a6addad72aecc8edb2af7710e9a2f2d1fb98df076594934cacd16efb955d72e6',
                                               '.agents/skills/codebase-wiki/scripts/bounded_process.py': '9fda0fb823a51b237a21280a05b32c915a8c182bf9c875af7d64d94429ec2355',
                                               '.agents/skills/codebase-wiki/scripts/check-dual-entry-sync.py': 'a2a57b8207e434da32af330f839e6643896ca4481887f1ad1cd7259a39def799',
                                               '.agents/skills/codebase-wiki/scripts/check-stale.py': '8d7fca9adfbe022804d4d65ace275f3560de2ede0eeb119dbda30e345e84ed94',
                                               '.agents/skills/codebase-wiki/scripts/doctor.py': '6dabfe61c62b32b506b2053d1b259d2de8d0999b6baebdd003fa0473d79e13cb',
                                               '.agents/skills/codebase-wiki/scripts/explore-functions.py': 'e176afc053ced17ff6323b2cf3b2d68bd92375dfba87dc3bfa515ffb3372e644',
                                               '.agents/skills/codebase-wiki/scripts/frontmatter.py': 'a33b588e1f06e1d69ac77ae7e51061e5df1c441d658d9c4a5a86f9f4a54b4368',
                                               '.agents/skills/codebase-wiki/scripts/functional_inventory.py': 'b89a0085b422469f4a96e0fe1f690992b2e38cdd332d86fc597da3d7dfa6d3f5',
                                               '.agents/skills/codebase-wiki/scripts/hooks/common.py': '5bbbd3a7e3ba44fe62eefec748cefeaed6758c1e68d4f2d3e6d56f9d9708b5be',
                                               '.agents/skills/codebase-wiki/scripts/hooks/wiki-log-reminder.py': '0584845d838a85f3664ed11383b359a9c7ba5c70b7c5d7c56f26f13d18b86813',
                                               '.agents/skills/codebase-wiki/scripts/hooks/wiki-session-init.py': 'a79658b36272347132c7e91ddb2669e67e89b3b53af1679e9766dfe237a9a782',
                                               '.agents/skills/codebase-wiki/scripts/hooks/wiki-write-guard.py': 'a1fdde87fd5cb6c301f33694c552fde2ee4868de1c896be8a17a004657e93e74',
                                               '.agents/skills/codebase-wiki/scripts/ingest-coverage.py': '3b3e29d693fb76503a42362dbc1106bd1598da47ed0ec8ca6c334ad5738182d1',
                                               '.agents/skills/codebase-wiki/scripts/ingest_coverage.py': '6e8f8d22ef2ff6e9c52b911c4b5cfafd56ac1b0250c053235ce788683d453d3a',
                                               '.agents/skills/codebase-wiki/scripts/install-framework.py': '746b2bf43d4f7dee731767e28632c60089b516959f14d2fa91a0c4240009693b',
                                               '.agents/skills/codebase-wiki/scripts/install_state.py': '872543220828bd7b45dc710f0a73366294a7329c8c2f01b3a6780f4c7c091cfa',
                                               '.agents/skills/codebase-wiki/scripts/lint-wiki.py': '8c4418f286fa0efc6baa96a9bf602eed717b8809bf2864318e6e55e476139929',
                                               '.agents/skills/codebase-wiki/scripts/offline-git.py': 'f43a6328e1b218b8d091088708b65977f248ff52cbbf5b2b583c083407ce5157',
                                               '.agents/skills/codebase-wiki/scripts/offline_git.py': 'bddfeeed1d9456d8a262869fd85072c6cc7c0aa13f7c07637e01b4db1bbe0a60',
                                               '.agents/skills/codebase-wiki/scripts/parity-check.py': '3332564ae8bd1b24babaaf0c1283282870a23b95da01e93ad2a0226e6c7507f4',
                                               '.agents/skills/codebase-wiki/scripts/project_scanner.py': 'cf003cf6b4b9740d7642e5b200a4829e2a3918c17c2cac66ba9f059486fa3724',
                                               '.agents/skills/codebase-wiki/scripts/rebuild-index.py': 'b62053d626c747e6a78cca11ed47de28fec683671bb16a14240b05286733eb58',
                                               '.agents/skills/codebase-wiki/scripts/scan-project.py': 'c4cbdcc36acbf8dbadfeca4537e60935a66eff1d552320612707dbde3eb1f46b',
                                               '.agents/skills/codebase-wiki/scripts/tgrep-search.py': '53b2e09b18cda940301dcdbd82b68f127939113861ef76a58903af7e75e10dd4',
                                               '.agents/skills/codebase-wiki/scripts/transaction_io.py': 'a2af7b97733c34616d825de37d3fb9fd670cfea02ddc86d1af95e62102f33e06',
                                               '.agents/skills/codebase-wiki/scripts/validate-code-audit.py': 'eb9e1835ef6dc73aea71b95909d2e1f77fd7af7d5d36fbd34a6baa099ade53ff',
                                               '.agents/skills/codebase-wiki/scripts/validate-frontmatter.py': '724652d19832bdc481c0a50bf55348907f5a1f4038ce8f077d5d5d24e99a893a',
                                               '.agents/skills/codebase-wiki/scripts/validate-log.py': '8c3b8b6dcc54f2a3ce73ca977738b6bcedaa25fb3a50accd3295d02487a36f57',
                                               '.agents/skills/codebase-wiki/scripts/wiki-stats.py': '73e7774695cff737dd28ab8733673b97f39f70d5a54363179086c70255922674',
                                               '.agents/skills/codebase-wiki/scripts/wiki-visualize.py': 'a22e56513d2283988e37eb41be3c6adeb4c6b9dbf04f3147ab95c0389e51153c',
                                               '.agents/skills/codebase-wiki/scripts/wiki-write.py': 'e2375b8085f6138b0aaec378732a9dd5635bb16261d833d593e8d93fc8ef3186',
                                               '.agents/skills/codebase-wiki/scripts/wiki_links.py': '8f36eb8c15b7830216f6f4ccd758e5102489589c7fd170f171073026b35eeb64',
                                               '.agents/skills/codebase-wiki/scripts/wiki_transaction.py': '45970a35b3649c872aa389783526eefbebe82a241dbc3a3a4552969a29ac5195',
                                               '.agents/skills/codebase-wiki/vendor/archify-manifest.json': '980418e6284e6e434fd7b9c69105c394d7710f4f06f204f74df843d299358b38',
                                               '.agents/skills/codebase-wiki/vendor/archify/LICENSE': 'b799ab081703e7821ae5096d2c1abdf14bbdc75e8ea1c4045998c36ed6db9706',
                                               '.agents/skills/codebase-wiki/vendor/archify/SKILL.md': '93434ad579983f4cff639c2b7230c311e0785cc48a25b66b1498e1802be7de91',
                                               '.agents/skills/codebase-wiki/vendor/archify/THIRD_PARTY_NOTICES.md': 'ae6f236bd0aef72bad196099aa8687cccff6e01cc3a60e6c32bbad688266f678',
                                               '.agents/skills/codebase-wiki/vendor/archify/assets/JetBrainsMono-OFL.txt': 'c1ab7c666206842a02b35b30770dac0d7a10156ed401c9defc3f02a754d89e90',
                                               '.agents/skills/codebase-wiki/vendor/archify/assets/template.html': '4fe243de7448f83d2123e987db5ec2539b662480a6e3ce3c90deb9e0c9ad11ef',
                                               '.agents/skills/codebase-wiki/vendor/archify/bin/archify.mjs': '175906c2287e86667ea7b23c829d2beecf8d62c920cabdc81579ee1cd8395206',
                                               '.agents/skills/codebase-wiki/vendor/archify/bin/delivery-update.mjs': '24d92f908d91ece10ddcefe979f7950f9250023813c41777022ae5d948aa8e2c',
                                               '.agents/skills/codebase-wiki/vendor/archify/bin/finalize.mjs': '8eb3fbe4724962e1bd02a9e47a54315c87697167f99500fad49cd8ac65886f64',
                                               '.agents/skills/codebase-wiki/vendor/archify/bin/open-artifact.mjs': 'b0ab5f37c4f4556f76040dc862744afe9d4b65f319f35e1f9b505e0344b9c409',
                                               '.agents/skills/codebase-wiki/vendor/archify/bin/preview.mjs': '95bdc09c7ea2679f137bf1bf4248cdb401a54da979ff4a16d518caafeae0070d',
                                               '.agents/skills/codebase-wiki/vendor/archify/bin/recover-output.mjs': 'b3f7db21b3fc5341326207c1259aa787730120f42179eff50e481b0c6ad1e2d4',
                                               '.agents/skills/codebase-wiki/vendor/archify/bin/visual-check.mjs': '394ef7f4a5aa64592395c12f3dcbf5013f3961a5074cd8ce00e5c2a05e208469',
                                               '.agents/skills/codebase-wiki/vendor/archify/brand-marks/README.md': '8b771a16322ce9ea47fdc00b9935e33adf0f3af608f2d735235443e15ef622e2',
                                               '.agents/skills/codebase-wiki/vendor/archify/brand-marks/catalog.json': 'e1a6c555cbf8ea36fb8100a4a25824e7ab87bebe9871e450ba05b6dea3b036d6',
                                               '.agents/skills/codebase-wiki/vendor/archify/delta/architecture-delta.mjs': '80f25a93c1ae6f40ebd6c066a3cfbff468fc48f258755d3740f6347a45ebe7a8',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/agent-run.lifecycle.json': '5ba36f5ce91ed428cb48b599e275424916d82b619b9a3231cbd1bbc3966fc54b',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/agent-tool-call.workflow.json': 'd67965d50872c97e4ff3476271e645bf19fab6b3ab44e111bdb44b063e3aa36f',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/archify-dev-activity.timeline.json': 'e9c8d76528e8c38a68d9a8df2499c462f6b9633292ea43bf33350546ef2fd3a3',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/archify-repository.tree.json': '970617ee844ecfb1bb792c677aa8b85688abfd2cf8ab2365dc03ea9e26e6b9c7',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/async-job-roundtrip.sequence.json': 'b8c6c52f1763ede2933c77deb8da59b3e06917bc41d27e66df896136456b859a',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/brand-aware-delivery.architecture.json': '211c126ebdc5f0124617b1067cecfb858143a1a18fd10621d01f5765c7de3b5d',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/cache-miss-request.sequence.json': 'f8486daa803fff6c295cecca4604c561fbbf9acb2e83326022b5a87639e8afe6',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-platform.base.architecture.json': '81d55a2e86fc39f6473b32dfba986a12d3b7a705a95821844865b1dc831c9fe7',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-platform.head.architecture.json': 'eb4ae056035dd3316414a5d7f6599525107b5d1af7bedbd905460ade77daf5c6',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-request.waterfall.json': '55a5f74699a0f0e44018a4a000556d43c90430b95f39accac6141af8318b5133',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/class-payment-processors-rendered.html': 'd94a3ea55770d1cd2685a7ad6bccf194acecf07b505f210ba56fd2d3307d52a5',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/class-payments-rendered.html': '40574bed3eb6ad5ecd1325f41597335676bed7242912f41ae2876af183e5a874',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/dataflow-product-analytics.html': '3ad4b3badbcd6440d1ca06ed87070e7e1ebe851840bcd8651cccd4536ac3f99e',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/delivery.explainer.json': '188cf8777816ac034dd5a92b04bf427b0f1a8dbfa0956ae072b2d4091427806c',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/deployment-release.lifecycle.json': 'e3dc105d03c1c9881160006cdace23cb5d8533803e337caf0ec287c64e775275',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/erd-orders-rendered.html': '3d0dcdda77c8436762c0b4e07c52457d5b16543cddc5e6aaf1f47d099b17a694',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/event-stream.dataflow.json': '3bdd77674282009c7c68d588cf8a3c495bc98a3be1b9c45327fd1801a6f83a23',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/example-rebuild.waterfall.json': '77d610013a5aab031df739c207b66ebc26e1740371b51da06956ecf06b5e9929',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/holiday-planning.workflow.json': 'b98354f921ca45842fed235db09fd4f19d94adc16865876f438c0d699d05e1ea',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/incident-response.workflow.json': '630be98449925d2716ecb8439f404b2bff5fe65ba905b0ad0baea6d96890c526',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/lifecycle-agent-run.html': 'c31f00939790af2b9f417d2dd440683382cd3f49c7d91d13953b5b1bebdf755b',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/locales/de.json': '77975293855578923fbbee29f478d9d84002c04d6a7b3e22cd9db8cf3fb414ba',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/locales/fr.json': 'ea1af868932eb22761094a4950b769fd0634430fe706fc4ea4335eca7f0529bb',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/locales/fr.partial.json': '8958a8354ffccce2ce63ac21b3f8a0f131086f532832445a3fe7feff02200397',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/locales/it.json': 'be8cd15fcd0311521dc8ae1f35bbcf8e33a180e20e5ce94fd0d65dec4e147e6b',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/locales/ja.json': 'bb6d66d7e1126c5c622423317a536728820d3fe686be90d0c9cc8f6ca4ff3e67',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/locales/pt.json': '8e3c6a054183e96465bd882bc23d38eafe19c0484eda5709f4e2b37e132e0731',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/locales/ru.json': 'ea673bf7156d87ac43d754839155a1a145aafa481b5de540e04d1f8d3ec008d3',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/orders.erd.json': '1777a374647084466f4d7ce3a968004be6ab70ac9cf82459b96bed7c556cdfdd',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/payment-incident.timeline.json': 'c1f535b3cc915ddd47ecd7df4e3ef02c441c8c3191daced5cf4422cff8dec95f',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/payment-platform.tree.json': '1e99f37b3845d67fa97c9a2ff33109981c23bfdb0d03ba05b7d92944dcdfc61f',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/payment-processors.class.json': '98742b997db4782981460e8110e5fba899d8500c92c086aa867c5c62c3b89222',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/payments.class.json': 'afba837f97a041e14687cbe8893523232c4afad7afd922d9b128606d1b3f12c8',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/product-analytics.dataflow.json': '8a635db9e51a5b1a8d2955b9d66f5b9a450e0a298432ce8f2e2f0be11f372e05',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/production-deployment.architecture.json': '610a5614667e8f108bdcf1769c9d7af5c3ce0fb62be3ea50550b10eb752e4bda',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/release-delivery.workflow.json': 'dbd5c174af66296caec372e7214cf4df7158b50a563508e16826b95ab8d1cd6c',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/sequence-cache-miss-request.html': '1d5900665532daa696681210023e08b95d6858c96781b4bbb26c677c301bcd0d',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/subscription-billing-rendered.html': 'b4f11e17fda7ed78ef818367f71de4898bb43eafe0a7757f26f4e1277bf16ec3',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/subscription-billing.erd.json': '89945699d92b9cc0ab91263cf38a07c350867d260eacd5d8ba1dc835fe2d22ed',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/timeline-archify-dev-activity-rendered.html': '692d8b48257e227a9ccc6a699bbbdf5a48c07cbcd08557bd8b48c1ecb3848aaf',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/timeline-payment-incident-rendered.html': '222c4995eac9e1ffcfabc1297174504f462149607ead1a281607eaaf9f73dcd8',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/tree-archify-repository-rendered.html': 'a000d17dd87414ada14f1e5039e95cb0504f7194529db336d72a2f2369d72a07',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/tree-payment-platform-rendered.html': '1f7b0a95699d6208fdaeda801cfa7e261b8ced13ac17be3de86dd5246987c250',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/waterfall-checkout-request-rendered.html': 'aaafa380d6eef4cebd8a7461ac1e7bbeb960b4d445139ce447b86af6caf6db96',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/waterfall-example-rebuild-rendered.html': '873b684dc631e1942979c5d02dfa4d789d24dc2a30a7b32abdd7df533c607006',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/web-app-rendered.html': '37b490991c6eaa483b36bd37b7886ed52fd5a10f2351131dbde8197807c07f73',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/web-app.architecture.json': '95e051b27a9e4a3307e194c0f666fca4af51470be7e2228d400ff48aea5b353b',
                                               '.agents/skills/codebase-wiki/vendor/archify/examples/workflow-agent-tool-call-rendered.html': '38220f39f8110f9f0b1fdbd96fd750bd33a3750de45dc2913827e3fc30224c85',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/browser-check.mjs': 'cbbebfca2cb58cde0791f349e4f13490c0d085ce2f8653279139cf2aed334677',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/charts.mjs': 'bb49c5e8e5d6ba70a511d292dbac6a47953a010b67a8563e5f68222c7b220390',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/check.mjs': '151211edd6f1b842ee63b1aef8682cb68e6237ce3b9e7a81e09667420f2b9b3b',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/diagrams.mjs': 'bb4aae343968db5a5ad70c368ad41dcc9d2ac93f3ace02645059daf33cab16ba',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/diff.mjs': '0851a6b9715a3f277308cb88c84a5ef5fc943f09a9e0a391a573438fe8a30fbb',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/inline.mjs': 'e024b719a365077b547cb3d50ac9909db7e080ca5bde62387e5d62ead3f819f3',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/layout.mjs': '656232369fe0394e35f827c1b5295fb8f14d315e7fa53d5f16248440519736c8',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/page-bundle.mjs': '1d4fc3f65b4eb4207a0c3b86a2968310f931a9b945fcd1fc3021ce98a29f7310',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/parse.mjs': 'dd0d05672e92453b1b1cea31372792cbe03aecdd80f21e2f3aa0eda49d3be853',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/patch.mjs': 'b2721021de474431537705d696325ea01eb946e9095e8476fad1802d2fb5be4d',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/prepare.mjs': 'd8ff050738d7c858d62641b069455482814de0c4bdf7c0872d0a2a663b1b0643',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/reader.css': '20ae425a84157c2d478241250975e74fca8938b47b85c5414149710ff4a3538f',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/reader.js': '202d3ad200accd89a1484fe64610d9bc8bb4544c14c3f51522ba74f965b332c6',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/render.mjs': '415c8c0638f42abc3b96f1b105453780678f1e33a9994f844cfbe4833670f25d',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/revision.mjs': '29032cab30c03b2e4c48730f40175e0e59aa4794893c02e5ae38668776c18288',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/sources.mjs': 'c6aae2ef90b6e49d16c1ccd5cfc5351a7716b8f9150e1c261dbd6ca8b8ca9ab5',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/validate.mjs': '4e14063082b4bced482e0d2f771de5b29ef805677fcc354dfd283b9e16bd1b0a',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/LICENSE': '311bccc30de6f7b9cbfb64232bb0c911ccb2191abe316550813ae25b2c7925b9',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/README.md': '47cb1894b1d248c49b7d79590a97fba294b090a7f2bac178a85baa79f2dae0d6',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/3DKXF73K.js': '5901afffb8349d0cb095e93494e8d3f36f09497b28a9255e066c52b6ce0a6c31',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/42UTT654.js': '365a5dcd61413ed715d375c053466ef89652aaa5065214720045d22d3198d7ed',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/DKTLEL5E.js': '91864eed78a6a3cc9791d20fb9b61fd8f458c12101662883cd23e755fd2a4cb6',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/EEIX5ZYH.js': '1e097466abf989151f92368e6ff7cb463e2ae191724e307ca2d004a58126b651',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/EJ5KOXYD.js': 'cb84c22da57a11eb988d4e671b12ff17018923619883ddf49cd0b0ab270c4bbe',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/GUJTEFZK.js': 'e8584ce5872c50c6370efc1fbce911848506d84ff6fa88e4f079f412b5e2f068',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/IZOKQ2GT.js': '80d3ebe446ae5447bf88c7f01b762478f51ce8cdd6e270b90f4b58534fc363f8',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/L4LY553T.js': 'd574102b3e5499e752513c2ba75f152cd447b9f81d877ddffd37faed0e7dae16',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/MSKIJHB2.js': '94317f9dabbe5793c8ed57a298b5a68474fcca6c62ecd07fabd9a3c6f15d3e23',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/RVARI57O.js': '3dc7661b060578920eab83aafd1fa261886e7e331d44f8f5d2f34bd0804027a3',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/UKSIWDDN.js': 'c0f5a984eaefaefa550d525670624e9d426bb7280ba33fcb5f9fa8adca804fc3',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/UPTXNAXN.js': 'f2fc18109dfb5ca72ea43c7951c4ce36d20a890b2fefb2d531fa751aa9911b87',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/XTDUIGUI.js': '1ed02bff674691de6cb6ce6b3863fb021b1508f33b992515faeac876d0716c39',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/YAYTP6L5.js': '9246835c2b1544ab95dd1b89b7ce4cfaa2a89aa26873f3d52f7e4a17ef957da6',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/core.js': 'ac428c1ca244f030f363e0d0f12e623df92c1439d2a211310d1ff73f0ed224a4',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/pie.js': 'a2bc92d2f8842b476cdb8a039455493db2c71d6a4e3a1b3dc97cfc1f409056d1',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/quadrantChart.js': '9ac8fc714b3973854efdd960fb6831c973e72624bb9b0bc091ada8958794ebfb',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/radar.js': '379748e709992f9e242028ad4a1b103f75ad693a84331c8fc33df0f258a7a9fe',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/sankey.js': 'a789e591ba81fd434418a64561005caf50760f11cbaa9d4dd589e777bbfe8e36',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/venn.js': 'e4bc9943916a8ce8b07d0848eda99d38f7e8334708998a5d951acf27a5f4a059',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/xychart.js': '817de14381d9ba413dc70947824ff2538ba532c232592035a5b836094434e4bb',
                                               '.agents/skills/codebase-wiki/vendor/archify/explainer/writing.mjs': '1030bc5b09f932e805f87390d8b51a1a23bc8dab2cc02068873621e26da8781f',
                                               '.agents/skills/codebase-wiki/vendor/archify/locales/README.md': 'f1f59d12d490927bfdb804b1a71e76ea057f2ef8dc1d98f9aa053343e0f80056',
                                               '.agents/skills/codebase-wiki/vendor/archify/locales/ar.json': '4a8d5c821a16fa94c97b68784481841c323e288d841acd84ac8415c063483a9f',
                                               '.agents/skills/codebase-wiki/vendor/archify/locales/en.json': '1e8b43d8ba6d8ae75c2b393b2edb43cac5e142f33cbc2d1a2351e0e8baf9e1aa',
                                               '.agents/skills/codebase-wiki/vendor/archify/locales/es.json': 'f2b971994cb9f7091758e605931b4b4959103ed0090916fe281bfb2f2e1e5cc7',
                                               '.agents/skills/codebase-wiki/vendor/archify/locales/ko.json': 'b7f2be52c61e4ced665ea62bb0670b4c2615a6c706127246a44bbcffdf65f8be',
                                               '.agents/skills/codebase-wiki/vendor/archify/locales/manifest.json': '9a377676b5d16f97a6a1f9326aadbb447321e9ceb5744718181796ce3dcce0d8',
                                               '.agents/skills/codebase-wiki/vendor/archify/locales/zh-CN.json': '83d870452e9ff3459a3cae88be6900d9a98b268e6cfba94b608a7c10f484e485',
                                               '.agents/skills/codebase-wiki/vendor/archify/locales/zh-TW.json': '0db367aec82cf92b08d4335d5ed021480801f7ae79b1e2c1a0c79b27d4eafb2e',
                                               '.agents/skills/codebase-wiki/vendor/archify/migrations/workflow-v2.mjs': '0eec02057b8490afca9b093de5ea6e636c7fad2361cd28a04cf2f3e4b6197434',
                                               '.agents/skills/codebase-wiki/vendor/archify/package.json': '8b4afe00581e6c08965c9dfc51fab8689989060663209f95c73cb2ab6d36e214',
                                               '.agents/skills/codebase-wiki/vendor/archify/recipes/scenarios.mjs': '1e93ba15d0782be535251bfb406cf8cc056291d84d77d33ca9dca01df743528f',
                                               '.agents/skills/codebase-wiki/vendor/archify/references/architecture-layout-repair.md': '6c90caa232c004fa43b8770c745b83672919deaf8909f2592a3ad5fcd4031953',
                                               '.agents/skills/codebase-wiki/vendor/archify/references/authoring-contract.md': 'c7c9918ee28e213defd4cb504f0440ae366a8db4665938d2a0db0b62da565901',
                                               '.agents/skills/codebase-wiki/vendor/archify/references/authoring-defaults.md': '11a2c60b31cb8a4bc19e83ff2e8351c1b5af93cfa091512e6d053a13288eaf6c',
                                               '.agents/skills/codebase-wiki/vendor/archify/references/brand-marks.md': 'd6e1a6ceafd07e48f27caf01655ea642365a5416ed0543b4022ca62750b58f0f',
                                               '.agents/skills/codebase-wiki/vendor/archify/references/delivery-contract.md': '0e283a418871a19c7adcc493c461ae6180e9b233f14ad95a19a9c15e109d2415',
                                               '.agents/skills/codebase-wiki/vendor/archify/references/explainer-authoring.md': '722c126f05192da499f75468e9c1b3001daa4a844894ebf45a854b6687a4af18',
                                               '.agents/skills/codebase-wiki/vendor/archify/references/repository-authoring.md': 'c1648fc0c1b85a3a9bfbf3a8919dfa741ff0b5a55ea310d1fcacbf6ee837e139',
                                               '.agents/skills/codebase-wiki/vendor/archify/references/update-awareness.md': '16b437a47790fda48f0e74f6aa053715fb06b6e8cd1ba994d1c01ffefa12a76b',
                                               '.agents/skills/codebase-wiki/vendor/archify/references/viewer-runtime.md': '7d35ef52a8f47e77e8ec827cea7c71219bf1aafa53b5ef72ad4f1e1437f882a4',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/grid.mjs': 'f6de99c32436feed3378b0ddef516bb4732ff27a89c543b50635d4d14a15a55a',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/labels.mjs': '3a0066a987d8ad20121d0f7261d8bcfd3659443a335ea5e47938e7779ae12d31',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/render-architecture.mjs': '50bf6f0748446ba99c4236e29e2e39755d5a2b8894fb598f104f7b3107063ca3',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/routing.mjs': '908ddaf85caaa2d5d4a17c0544489ad9500614914c64a1d2ee2b96c4cc9ad4b3',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/class/README.md': '33074161e184a98dbb2b65d0ee308779b216a3c97dda4dfaa2bd6e2fb2e9f526',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/class/render-class.mjs': 'e4943c1e91062aba7c72715e4887165f03908de03a1c99dc71f296bb0d1214cf',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/README.md': '3e9c8368e5aab1e686817745628d6da6e584b5009973ae1ee8e4fbea1f324ba5',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/dataflow-compiler.mjs': 'e27a9b69876927b7285ce14569d22b92e32e8173fd953184ac13a8a02408e257',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/joint-label-routing.mjs': '8d1fd73d0d6055f6c551dcbc7ea3b01e4b801216c3101b2246e4172a564beea8',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/label-capacity.mjs': '187af128f09630e512931b22bb301115d2a4d72c925cf02d3fc4736fb1846cb9',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/render-dataflow.mjs': 'befc8bdacd86c07dd0b65a4b9635632a1246dd8dae7cb98dcf6d31dde361da2c',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/README.md': '2dce4b5da474d2b1f4190d34f5f3b625e2a479460da8ee89b8dbe0481e9245f4',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/grid.mjs': '1aa4644d8ef13fdebe5adf48377c0755222a0288f6cc487faf052d7957a78a32',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/render-erd.mjs': 'ed180a39c00bec377bde0c48c8af798bb93e97d0cf006dd321a9ba14d5c50d7e',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/explainer/render-explainer.mjs': 'a646f6e5450bfcde6bd0aac23487d0f9d7feb947b307079f9a6f2df27087fe93',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/lifecycle/README.md': '42aa4d37721661d1f59babb7e6467d910c7569d8573add2679c04942f5ebd72a',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/lifecycle/render-lifecycle.mjs': 'b700af01fa3848d7dfdf492b9efaccc7b384e6ad509a75bf9ac9af2038e4efc6',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/sequence/README.md': 'd93cdf05140ae60f8a5df495da5cd5c9dc492f2338760c53626f3943454d00b3',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/sequence/render-sequence.mjs': '249689c4de5636bf7d746a04b3369f5576b91f76ea533502b313f943da4a8a95',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/atomic-output.mjs': '3e0031540454442120046a54c53c39e56feb231264fa2a3ad25ac53523d4e58a',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/automatic-labels.mjs': '3f3b63cd9cfd242968a739ca703291d7788567ec5699b5e7d6a11a4079e15917',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/brand-marks.mjs': '87436fa956c98dc9bbabf826d5f254587c1b3e7a829883f4098e04c62f4b5345',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/cli.mjs': '9df5e6efb3dddc50b72d0daf3ca9d2b611bab31c5f1076f6769bd94999c5688c',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/desktop-readability.mjs': '55ee7aba702d7883a08b6e54b39b00d5a17918a0c6bcf0c0fea19034f4de8990',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/diagnostics.mjs': '4635119e65f77f28f0a81c038642c7d7de318ba9400073f37decd59df258dcd6',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/engineering-profiles.mjs': '7e99f9d5423f66cc9ab6224da56dc2d5aa6c6faec29178034794e9db6b5b2889',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/generated-brand-marks.mjs': '0f157d229c12df6f53763a3b88684baa5803a52484c49c4d34ec40b8743beea2',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/generated-validators.mjs': 'f9e6d4f4ef5c5ab98013563c7ea1d27d58c67111832bd4167989dc0c88405181',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/geometry.mjs': '818f6c000595f11a915cce2f73b5deb1a82ececf6c578a22bee70099988ea7a5',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/i18n.mjs': '1e6601157babd70c455dcddc93868f4665e56e7e723708d95dcc791dd1b636b9',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/layout-report.mjs': '979da7226c5080cb16fb352236d5705cc79c06c15d0a3550b95963af02c63b6e',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/legend.mjs': 'c33fcb54cc5aa60d788154036daa165f85d2e06d28aa9f1d4a73705fa278de70',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/node-card-style.mjs': '80a0d473b936ee198e73cb89addd43a6344fb81da94f9fc88c53ae759cbf748d',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/output-path.mjs': '7422139101abd93493918898a97bed06f2212bfd411d3514cd229b6d57a3797e',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/owned-temp-directory.mjs': 'fb94515f8cd4b6b28799a7367745235822e2169534b8200791600ce7c3953a0e',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/path-semantics.mjs': '4ef002af9061c06634a07de6d199fd7d13e6c50561c792fd018118bf3e065f52',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/portable-path.mjs': '26130cbcdae9b9f082486aeb5feec9c5fe57905d2ed8e30c8081b9710e2e8ac3',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/repository-evidence.mjs': 'd1e14f82ba07eb4df9fb0986b4d0c02110d1eaa05a4454f33e92bd1e5dfdc8d3',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/repository-location.mjs': '344044d8240a093919894bd63278652bd01b3717c5b49fb174a6f77bea28b839',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/route-quality.mjs': 'c9cb9aae3a1623667f0490ba755bbc0ba57e5957e7ea56379d872eb1f2bb2090',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/sidecar-path.mjs': 'c23cac8bcc265a74e2920c58d0968d1ffa06c1328bdd9cfd07755d4df2f22974',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/spatial-grid.mjs': 'e728bf6a729972f95ae09e368ea370490d10ff94d49debe2fab2e9bac923ee1a',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/svg-path-analysis.mjs': '4c498ef5ba090a2d658c2ce3d80145f4cc63da9462f547b621206250096957c5',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/text-fit.mjs': 'ebd499072ef4fe31c9aabf45a01c204a9c2c142d45f087c3240673f90f477038',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/utils.mjs': 'd0e8692b8acdc6993578c5d4aeb67065effdf5bf4cf2cd127bf561c677af38f5',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/validator.mjs': 'f5cf5b9aa3623a456e9a07f0c5f08fe09a0a67d3ba356e32937c3287c75c3bc9',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/timeline/README.md': '377cb185f8ddfca2a0349d122e736a6fc832d5c8e0555039f0e0bcc4f5038c86',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/timeline/render-timeline.mjs': '125fc65b2cd2ac725a3ad655f4dcb8f14e158e21d04af72924839830181e294c',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/tree/README.md': 'c1afbcb94e026910987199776d76896b58b7947db2f94d90d1da608e44ca9a35',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/tree/render-tree.mjs': '4e2ba7d4a3f567760c3801e7439bd18fa28acfe51e581479bd56ad549e240b68',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/waterfall/README.md': '13afed9d91d02bdabea0b920c23cd6ee851a42e53d30e80042e2aee4f845ecd0',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/waterfall/render-waterfall.mjs': 'df95d32ef3b790c9b830f5e7a5741d71ae14b9f602d65db84bc60235a74d3290',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/README.md': 'd6f13218145cf373fafa6005eb718c1564a424b486253048b11d242c33c445aa',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/render-workflow.mjs': '304df0df006c44ab01ad534f34cb48cbe163f7ed2e7e2e8490dfee88827d3aba',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-compiler.mjs': 'a84fa7570341166e9190892b4ab9bd5fd1ac63290cc9ec5a48dcaaf8a4183a3f',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-migration-geometry.mjs': '47729f32eae163c05c249cc0a663949fae745a9c74fe9548c83eb361b31e285a',
                                               '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-placement-repair.mjs': '3ee6e83c3a5279e1af2b06db39fd39c3348264b2daa159a94cda3e1d8de5ed7c',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/README.md': 'dcb6e86f3d1591004c669764ec62558bd01384c2e9155bb82d8a3be1c3842e05',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/architecture.schema.json': 'aef992b585a18a4016b8207254fe43a6227b0d45322a1ba95e0f69a80fc8f8c1',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/class.schema.json': '0ecfb9948563166c4f23df784d618ddd93f003ee61402a9349c5f63b0284ff2a',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/common.schema.json': '3bb6bde1122ebc1d47f73cf12400015baa0c7e5650e5780b0e89773d7ead4def',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/dataflow.schema.json': 'f01b2faafa5fd6e300f6b5045eeca70f70226552411180442d6e528dd45172f1',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/erd.schema.json': '83aef0349f3cd415a00da4ed30c7864056dc9599627e004e6b7168ad4149ebc8',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/explainer.schema.json': '9fc54042927602b1c37dd130061989f7d9a90718888ad75943275be2fd7d1371',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/lifecycle.schema.json': '151befae29a68833ba26e7848769e89ab9dc71fc5bba234a91a62307338cfa49',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/sequence.schema.json': '97af565f8b6d8fbd4b5be40ddb52f4943accab2cf4f386d695e800d367dd4f89',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/timeline.schema.json': '4a657251d454bde44ef4697c960fe7503eeb4db4e50f9540c7e2d54046dd0769',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/tree.schema.json': '65c794a1f522ce336afe787bd59adb63a81f57a5bba3ac266f2bae5c3a07b8c3',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/waterfall.schema.json': '7c3000534b491ce86b96ace528e9bd5a453ba3d14294a724da3ece4bd83b51f6',
                                               '.agents/skills/codebase-wiki/vendor/archify/schemas/workflow.schema.json': 'e13a1ce3b841376c8c6f6b9cb8152f8c0c7d70a77a2960fecdfe9025de83dc25',
                                               '.agents/skills/codebase-wiki/vendor/archify/scripts/check-render-output.mjs': 'dcfb6c8eccd08bd7ce4b9fc1928cd4c3a6794b49a512e0afa1aea87e1e332195',
                                               '.agents/skills/codebase-wiki/vendor/archify/scripts/check-update.mjs': 'a1ed8be99a484d81964c9d66938f813fb3726690aace3e982e777ea8bca5ebbc',
                                               '.agents/skills/codebase-wiki/vendor/archify/scripts/delivery-update-child.mjs': 'ec231c992ab9b548c735698f209cb350d4b137aad2a5e8cb1374e692b6b38064',
                                               '.agents/skills/codebase-wiki/vendor/archify/scripts/render-examples.mjs': 'c2c99c4153cf21f0526cf3f041c1d81716017be182d404173f8961fa494e8c8c',
                                               '.agents/skills/codebase-wiki/vendor/archify/scripts/update-contract.mjs': 'b6eb5e18ebea770c0a0c2cf2ba45d122d85abe61e94b9a5426602a9f84910b31',
                                               '.agents/skills/codebase-wiki/vendor/archify/skill-release.json': '1ea25551e0359e547267d40e83812ffd1a7bdf7398826b65f2a2fcf1a11ba596',
                                               '.agents/skills/merge-reviewer/SKILL.md': 'c3c58b490d50783d8aee0049cf2cb6c2345aa3e02b2128cd333b08cecf5f9b81',
                                               '.agents/skills/merge-reviewer/VERSION': '3b2234b65d3aa488b122baba61669c187293385c0c348b8c80a775459ccea55e',
                                               '.agents/skills/merge-reviewer/agents/openai.yaml': '66e231642ecfc1a94232e894c5935b21bfcc607650c8e6413740def641cfd104',
                                               '.agents/skills/merge-reviewer/capabilities.json': '33790445834cebeadbc69b9ca84ee0f8ac1a71cfaef7393b927cc25890292149',
                                               '.agents/skills/merge-reviewer/references/authoring.md': '7ebf2e1b43813fdc5574397f9a0351863c9543f3137c0bc06fca2b43cde79111',
                                               '.agents/skills/merge-reviewer/references/contract-boundaries-v1.md': '6239cc9d2bb2f760f34f6df403aa10947e8c0a5bbb09849f2124f716f05bc061',
                                               '.agents/skills/merge-reviewer/references/contract-boundaries.md': 'bf0d6cd60ce242f0955bcde694c836022f32f8f09cb85d2acc03793a74f4a0b9',
                                               '.agents/skills/merge-reviewer/references/dependency-review.md': '9a3103b76aa796f9c184d8d17982c8529e5f66c7f8363cc3fc006756b4cdde77',
                                               '.agents/skills/merge-reviewer/references/paging-workflow.md': '6415ff3f262e81153b725b083e1a0f9b81abfd17cb47aee5f299eab970d11461',
                                               '.agents/skills/merge-reviewer/references/report-style.md': '55dd6cf690c8a07eca8351d5ac53053b31612cde5c4305e88d7a19d54a580565',
                                               '.agents/skills/merge-reviewer/references/review-rules.md': '395decd126bc44e9ec91ea921deae2e5a1ad1d24205434e66e637e3c404b1d55',
                                               '.agents/skills/merge-reviewer/references/runtime-controls.md': '1958e9533c34e3fbf054613a621f9d3a6752ba19b2f6ca08aacb5897c88531c1',
                                               '.agents/skills/merge-reviewer/references/session-workflow.md': '4bc1c82e2ab59aaa69701c0c44abacc8c350d4fbe27ac7c88827bf64a94869f3',
                                               '.agents/skills/merge-reviewer/references/usage.md': 'f0594e83ae4fd811e711e8ec462a94e1e599042e9aa2ca6a13c136adf39858c4',
                                               '.agents/skills/merge-reviewer/references/workspace-review.md': '5ec4661c2dfd786a89b9efce785f9e742e646cd44d5162390b7371bdeb0e6023',
                                               '.agents/skills/merge-reviewer/scripts/contract_boundary.py': '5dda86b6a17f0120594ef6a77bf8a0e8d68fd358e707a3752e44cd2f5ebf7785',
                                               '.agents/skills/merge-reviewer/scripts/dependency_formats.py': 'ae885fe1b5c3efd506c43d79fc5965f0ae7591e6291178603cc60f2282f2c113',
                                               '.agents/skills/merge-reviewer/scripts/dependency_gradle.py': '0be12e1b037b36c57f2d6b27aa994a93d4ee4422cec59f6536fd403f6f496997',
                                               '.agents/skills/merge-reviewer/scripts/dependency_locks.py': '9bc5c8a7dc56ae2826db6898068ce821898c6ace2ea69c37634ec9eec8e3f1a3',
                                               '.agents/skills/merge-reviewer/scripts/dependency_maven.py': '7c334376437db097d794dc6cff387c86f0671d49d00af1464bd624f7e7fb52dc',
                                               '.agents/skills/merge-reviewer/scripts/dependency_npm.py': 'ad1b3768d8d9b46ed0cb190fe4af7daf20b554fd6491265356df32bcac279ac6',
                                               '.agents/skills/merge-reviewer/scripts/dependency_nuget.py': '9435b224113b4ef44dfe1ad639c1482b28a761615f7e97c5871c669bef46f8bb',
                                               '.agents/skills/merge-reviewer/scripts/dependency_public.py': 'dac97ca7bca62433f6b3f4597aa0ce979e7a897e3d36c69d0a2e7baed2e1d4e0',
                                               '.agents/skills/merge-reviewer/scripts/dependency_versions.py': '9b33df08c6ba2167092cae4c4377830b650c41972970c67b480ec1f37f1fe6ff',
                                               '.agents/skills/merge-reviewer/scripts/dependency_web_cli.py': 'fc0fe25f148674ee5c839425d9bb75393b92be0c50628d2b545ee15a298cd838',
                                               '.agents/skills/merge-reviewer/scripts/git_network_lease.py': '374185d44956222824b89d92d73c03cfad6f9b1c433bb4a94e255a7dd97b7bec',
                                               '.agents/skills/merge-reviewer/scripts/git_review_context.py': 'b8e4b0fa08c946533e30ce051c0236c9dd55d284d10e664f80585464d50ee2c1',
                                               '.agents/skills/merge-reviewer/scripts/merge_parent_coverage.py': '6d692d41b19fed8d98c92e74c0024901155117b5e1bf254cd55275396bf028d8',
                                               '.agents/skills/merge-reviewer/scripts/repair-workflow-lease-native.cs': 'ca180515c08e6195ffdb94320b65621326dc8e1f1e9d08af1541548d7857c53f',
                                               '.agents/skills/merge-reviewer/scripts/report_publication.py': '6718678adfb1e836086e0fc12114b985c54208d8df353f140b0456d5ae60f921',
                                               '.agents/skills/merge-reviewer/scripts/report_receipt.py': 'dd5a38bde66441b03cb9527286337b79c1134af0da1a863c7d946dad1447255c',
                                               '.agents/skills/merge-reviewer/scripts/review_author_operation.py': '5cdba1616a81e0bf6ab71088316ef6f53ce8b1e4f637de0bb09522bef9d2017e',
                                               '.agents/skills/merge-reviewer/scripts/review_authoring.py': '324ae781270e71b99cd89db6a8dd42db7d7384e269dbe893021874d4c31a1d93',
                                               '.agents/skills/merge-reviewer/scripts/review_checkpoint.py': 'ff3644b39e467308b2d321cb14a6aec4a0fd4e6469a4c36e523dff21181ae8ef',
                                               '.agents/skills/merge-reviewer/scripts/review_content.py': '2c6889484c3b5602f4d109e17b62f6be167a6d25d8d181d3f9e0b466a2c657a4',
                                               '.agents/skills/merge-reviewer/scripts/review_coordinator.py': '7b5c2f2132eb4b356ce202361c4a07bca053aabb7dd5e55c54a5c9bf13bb4c27',
                                               '.agents/skills/merge-reviewer/scripts/review_coverage.py': '3cfd8432bc9dcf757829a1233c234d00a86ac9ec2fd9378f67d9e3e2cd138e32',
                                               '.agents/skills/merge-reviewer/scripts/review_dependencies.py': '2d4cfdf02388ffcdf9a186f1405bd3c733fa4ef1c90ef1eb3b7a8943a1e44f37',
                                               '.agents/skills/merge-reviewer/scripts/review_diagnostics.py': 'e5c48d89fe80b26f05ea0988fad12841ad16adb65c63658fd804d861fa297703',
                                               '.agents/skills/merge-reviewer/scripts/review_finding.py': 'b6c1f999dc5979f09465140b8d759ae254ae32756755a51cd138f03e358e8920',
                                               '.agents/skills/merge-reviewer/scripts/review_flow.py': '72115b9d36c68363cfb60a1395d2f9d3992db7bd103939dc5ef9f0211b84239d',
                                               '.agents/skills/merge-reviewer/scripts/review_hunks.py': 'a676613b871e825536f040a765f9c6787d6f27e6f20b8f85d64a0b0a183e20b8',
                                               '.agents/skills/merge-reviewer/scripts/review_manifest_recovery.py': '17797b2971ad310eea344ef85c36933c8773fc5e397943aecefeba28fcf17e8b',
                                               '.agents/skills/merge-reviewer/scripts/review_operation_schema.py': '54c57172518f636e60353d4180cc413c6026d5e8173c0d1ed9ff56e085e2c01a',
                                               '.agents/skills/merge-reviewer/scripts/review_outcomes.py': 'c39e78bf2dd5d777fb83b210e89c279d1bb3570d33ae69ace94ad87f214e03b8',
                                               '.agents/skills/merge-reviewer/scripts/review_paging.py': '50f477ac9a413e0706f0bd4925159afdd4e718c48d3617316a637a6555dcaa7a',
                                               '.agents/skills/merge-reviewer/scripts/review_policy.py': '75994a43edca85100af5062d1da69adc71c3be233f0210e64fa9c0556b4ef57e',
                                               '.agents/skills/merge-reviewer/scripts/review_projection.py': 'be324c2e40bd153551d2a9c24a182eae3eb38c4a6011a32a2774ee83869bca8c',
                                               '.agents/skills/merge-reviewer/scripts/review_report.py': 'd4bc4bbcbc8439425ebae172d57872e5e642a3dba175b2ed6902c91cfb5a3f0f',
                                               '.agents/skills/merge-reviewer/scripts/review_runtime.py': '4690a58ce65ac70e13db1dc9b2391322aa3b1e78f6f91804d1e7d1b14f8d3ba5',
                                               '.agents/skills/merge-reviewer/scripts/review_search.py': '55347a057937950892852bde644b5d3778c9882fac6aa3a27335e1c8e9dbc2c6',
                                               '.agents/skills/merge-reviewer/scripts/review_session.py': '11411ad1bd9fb89485d1c1d8a389b6a315d164ba37835662560a376d3e3fa291',
                                               '.agents/skills/merge-reviewer/scripts/review_validation.py': '74906a08abd0dd39351c54821e4868f2b47d9b7d5b9115538e27ea283be20d55',
                                               '.agents/skills/merge-reviewer/scripts/review_views.py': '8bc0ed257f1ce38b3d10b85c4444bf42391fb2b23f267aeadc3e3eb10cd33497',
                                               '.agents/skills/merge-reviewer/scripts/review_web.py': '181c4ff2c17535e2176180b9de8506f80c940235222a80f9d0aee155138bd4c9',
                                               '.agents/skills/merge-reviewer/scripts/review_workspace.py': 'b15d734b3a65975192b911353c43cf5b496ea40a72c71b88d0b7f410e961099f',
                                               '.agents/skills/merge-reviewer/scripts/windows-lease-process.cs': 'fc3ec2b804295150b825aa1ce1ef03799d5e1dda17ab8cd0d96d7a5031508ae7',
                                               '.agents/skills/merge-reviewer/scripts/windows-local-lease.cs': 'a6d5fc292d730bff9c7f4b36ad8a7e5eaaa43c58ce9124c636ed5b140ca1ab0b',
                                               '.agents/skills/merge-reviewer/scripts/windows-local-lease.ps1': '82bab331d3fc26ef537c59bc97d1670e193ab61f0f2c20eb40989e42878dcc0f',
                                               '.agents/skills/merge-reviewer/scripts/windows_local_lease.py': '7b6a8d45245044f767ca2fc04d9ebdb3855be9d0515007d78afca3ca8b8c325d',
                                               '.agents/skills/merge-reviewer/scripts/workspace_report.py': 'a90c13055edc9b36ececf48ece32684e0be66fad91375e8c92f82b44c2a67632',
                                               '.agents/skills/output-style/SKILL.md': '81242c4ade01f2fe1dba1a83cdacfb3eae9225da71d414b57f383454141452c9',
                                               '.agents/skills/output-style/agents/openai.yaml': 'e12a71c6a619ca42cb29bf553959c83ee428cc3e0224e9c3890394a0a4c7c3a3',
                                               '.agents/skills/output-style/references/examples.md': 'dd4ef423b59527199e5edb4de75fb0fba4e43d12704bf6d0cfa9c3dffa51c61a',
                                               '.agents/skills/release-reviewer/SKILL.md': 'd600a1fed772d6106fc17f22443a834e9fc72b43b379add819a18544079cd3a7',
                                               '.agents/skills/release-reviewer/VERSION': '355a2e14f6a7f2cb387d9d3b75a3550980d020ee1d005b139b62290c1645068a',
                                               '.agents/skills/release-reviewer/agents/openai.yaml': '942fe9ffa49d82c5ad1380d0cd960f0d37467c8bcea99f99fde67bbe1b2acfee',
                                               '.agents/skills/release-reviewer/references/evidence-workflow.md': 'c2c12b4e84cab5c445c641a5aba9c108709a79b294f28499d8d40a40db456fd0',
                                               '.agents/skills/release-reviewer/references/fast-session.md': 'd3a1e7e72de26be43658a7e7022d95ed9f1cca86e8f0e5c4a048db506cb1d7d2',
                                               '.agents/skills/release-reviewer/references/group-review.md': '7cbde2721a05af396a955d335fc26025a07cd8e6afc9546cc7b844ea06c0b91b',
                                               '.agents/skills/release-reviewer/references/report-style.md': '4234adaa275f000632407140dc8a5c04a57e8eb1c75d62fab61ade239a35aacc',
                                               '.agents/skills/release-reviewer/references/resource-checks.md': 'f95a45a24cf1187abba56146a46654db11054f8de44a780169b6246a6dd2e93a',
                                               '.agents/skills/release-reviewer/references/review-examples.md': '4b52716742db6e8ddcf9f6abeb0e7132c7a3505f917955b923db4dab9d1bfd11',
                                               '.agents/skills/release-reviewer/references/review-extensions.md': 'c1fc2875748ec20c176d2afe37c5e6fa7fd76021608546e133aef70f1d1ff1bb',
                                               '.agents/skills/release-reviewer/references/review-rules.md': '61b36f1d04f4c6bea480c817dca8e053e762d5b62d3a23dad1594dd2abe6f7e4',
                                               '.agents/skills/release-reviewer/references/runtime-controls.md': '0faca777276ae0b47eab941c2472f5c3be0971db3c65d81df8c748c63ba8bbf1',
                                               '.agents/skills/release-reviewer/references/session-details.md': '4cbc07d44edc2c7e302affa4eabc38bf5926fcd307d905a44ad9410fd605109b',
                                               '.agents/skills/release-reviewer/references/session-workflow.md': '4f5be844a5199339bdf5fd46750c1defe73539db51a22f9bdd6b2b8d9d62e59e',
                                               '.agents/skills/release-reviewer/release-capabilities.json': '8fc329db2e2cd94251eb2ad6e046c23913f9f0a794f94fb64dc7ead70e6f3c43',
                                               '.agents/skills/release-reviewer/scripts/chain_review.py': '7819d6742c7f5f8ee4f437e9741dd02f70ece93fb86e7a2080077c10317b86ea',
                                               '.agents/skills/release-reviewer/scripts/coverage_policy.py': 'cc036e79496c88e018befceb407205d75b7cb4bafda71911af2959842982b2d1',
                                               '.agents/skills/release-reviewer/scripts/evidence.py': '8a4bac32deace08db0c9c9150368d8bc2094fb023465a94bc7c03fa9db453c73',
                                               '.agents/skills/release-reviewer/scripts/frozen_evidence.py': 'df8a10dbb0b713822be89e7c3c79d1f9a307afec101f929065293a8c08af4eb6',
                                               '.agents/skills/release-reviewer/scripts/git_network_lease.py': '84422b5739531a674f6b8fb761b9769eb08dbc2ef9e7ca3b8a4acf85a9858f51',
                                               '.agents/skills/release-reviewer/scripts/git_review_context.py': '64ccc40000207e4016b46c87f9a99542d0955a29fd4268181e88bab3dbc6fdd7',
                                               '.agents/skills/release-reviewer/scripts/git_support.py': '4d453afb7bfe9ca1bafad1d2e41ad7c5a6d9c83f64b15841be203b7c56411638',
                                               '.agents/skills/release-reviewer/scripts/group_context.py': 'dad6acceeaed516a5adf8722e74d8c0febfe597402236fb6ce3b68fbaaf2cd3f',
                                               '.agents/skills/release-reviewer/scripts/merge_parent_coverage.py': '74bd4f88ce9732cf412381d52f7678f235347a278eb08b0677eec8c947980a4f',
                                               '.agents/skills/release-reviewer/scripts/release_candidates.py': '9c37a73cb47cf272916914e3cdce3535bd5848968919cef94d6fd6a49d8a3687',
                                               '.agents/skills/release-reviewer/scripts/release_report.py': '39f8039e395fd0961c30213d15e85aec44e781f348872f8746c6ded64bed0b38',
                                               '.agents/skills/release-reviewer/scripts/repair-workflow-lease-native.cs': 'ca180515c08e6195ffdb94320b65621326dc8e1f1e9d08af1541548d7857c53f',
                                               '.agents/skills/release-reviewer/scripts/resource_rules.py': '0f6b950f3314233bc927bed98fa6c4fde31da9c72b46aed031414457c077ea4b',
                                               '.agents/skills/release-reviewer/scripts/review_coordinator.py': 'ebc0231c3c3510c340e3fa866c011728b75fd16442e57909288fb1acbebfbe7e',
                                               '.agents/skills/release-reviewer/scripts/review_flow.py': '222fab498da0b22e3af07095e2d9cbb3cc5fa7d81a189427d3154e1dd9528ce6',
                                               '.agents/skills/release-reviewer/scripts/review_history.py': '6b5646198b4b571b58a221728eb67ebd9d3685ae9e428a9c40a61c0defa9e58c',
                                               '.agents/skills/release-reviewer/scripts/review_paging.py': '7547c3692a8eca3e253c5077ad2363d401b77c3f580751dde89e66d523238a51',
                                               '.agents/skills/release-reviewer/scripts/review_readonly.py': 'c4c34062e04df454bcaac93a49694a9720180a353211657d253b0a023309fea8',
                                               '.agents/skills/release-reviewer/scripts/review_redaction.py': '46afcd3c6fcb81105d6ef5fbf96dd33a526d9657e508e93cff535303a83b2e4c',
                                               '.agents/skills/release-reviewer/scripts/review_runtime.py': 'fb8fcfcdec361518816ba8d76041ab31230a148ba6853bed82ec185833d93cbb',
                                               '.agents/skills/release-reviewer/scripts/review_session.py': '8c5ffbad1eff994e72fed6801e7f775496828ffc963a65e7903ceb8ec615d38b',
                                               '.agents/skills/release-reviewer/scripts/review_sync_refs.py': '694dd0d3d5037e5d2652cfe4d0e747f7fa5168164170e0ac4c86aff6bc158ead',
                                               '.agents/skills/release-reviewer/scripts/review_worklist.py': 'df4b3bb3538e8ac5f23c3613e9ccfb0b0570b1466bbeb8360c1465332fb71e88',
                                               '.agents/skills/release-reviewer/scripts/rollout_review.py': '64e726edbf63b70f0f186cd230a44a60eb29cce8e59e1b9e7639a7a4847d959a',
                                               '.agents/skills/release-reviewer/scripts/windows-lease-process.cs': 'fc3ec2b804295150b825aa1ce1ef03799d5e1dda17ab8cd0d96d7a5031508ae7',
                                               '.agents/skills/release-reviewer/scripts/windows-local-lease.cs': 'a6d5fc292d730bff9c7f4b36ad8a7e5eaaa43c58ce9124c636ed5b140ca1ab0b',
                                               '.agents/skills/release-reviewer/scripts/windows-local-lease.ps1': '82bab331d3fc26ef537c59bc97d1670e193ab61f0f2c20eb40989e42878dcc0f',
                                               '.agents/skills/release-reviewer/scripts/windows_local_lease.py': '7b6a8d45245044f767ca2fc04d9ebdb3855be9d0515007d78afca3ca8b8c325d',
                                               '.agents/skills/security-reviewer/SKILL.md': '29e3875b127a82b4faa82ddccef6e861b7b2d09c83d52dda7f8dd72dd6e966cf',
                                               '.agents/skills/security-reviewer/VERSION': 'e9dd8507f4bf0c6f42458e41aea833ad0bd3f6127272335eee9bf4d58541ed67',
                                               '.agents/skills/security-reviewer/agents/openai.yaml': 'a7c353973e0dc135eec9790985a24c1ef0fb649e4cafcc433804ce264f6f0075',
                                               '.agents/skills/security-reviewer/references/draft.md': 'e0cb89cbe4b1af23a25bee47ddc60966b79568c80652bbe68de7e4b48f46e96b',
                                               '.agents/skills/security-reviewer/references/review.md': '46933980697517383471307ad65c4e24412ea43a3754118b72692a378cee209a',
                                               '.agents/skills/security-reviewer/references/session.md': 'edc2306ff3f45f20c61b4f024f7895d4c4f19ef93edd6e7d9567f10855e7c7a5',
                                               '.agents/skills/security-reviewer/scripts/evidence.py': '07b54636d8fc24c2d82dda22c1194d52655d11079ab51a62e176c8af222fc17e',
                                               '.agents/skills/security-reviewer/scripts/report.py': '8fdb72145b38ae3f8c2eb6f76dee83fa3b9544f9d6ec825f1ff5083b0054e81f',
                                               '.agents/skills/security-reviewer/scripts/review_session.py': '2d7797fe263e4bb7b5287e519562e36da1ea9a8e1d8f935cb95f098a58b12d0b',
                                               '.agents/skills/wk-build/SKILL.md': '38a190603448bd08f41a8e2dbaa1d2a8339022a23b29d550e7f82f8736401e7a',
                                               '.agents/skills/wk-goal/SKILL.md': 'f47bffa368fca6ccbd439ad7d6b82541da969bd6aaf67e0d7e4bb88a90518d30',
                                               '.agents/skills/wk-plan/SKILL.md': 'a8825660a00c7ea88f0af3e52666066dccbc1e35edbef55896d5abe2a4d7689b',
                                               '.agents/skills/wk-project/SKILL.md': 'd424139d0eac06aa65b8a6581ccc5ef824544511cbe573fdb637526990addca5',
                                               '.agents/skills/wk-verify/SKILL.md': 'bf52cf08d3baaab36412bd531dda12517a358e41ce634a1a48638922ae2b0518'},
                                     'overlays': {'archify-no-hardlink': {'added': {},
                                                                          'replaced': {'.agents/skills/codebase-wiki/scripts/wiki-visualize.py': {'overlay_sha256': 'a22e56513d2283988e37eb41be3c6adeb4c6b9dbf04f3147ab95c0389e51153c',
                                                                                                                                                  'upstream_sha256': '278e2b392306145f92bef4994c01cefca7379be1eafdd040cb5a68aa3a291029'},
                                                                                       '.agents/skills/codebase-wiki/vendor/archify-manifest.json': {'overlay_sha256': '980418e6284e6e434fd7b9c69105c394d7710f4f06f204f74df843d299358b38',
                                                                                                                                                     'upstream_sha256': '15c1b258d6958b964d4bf41f87e596e79ff5751cb438173c6b4f95bbad519509'},
                                                                                       '.agents/skills/codebase-wiki/vendor/archify/bin/archify.mjs': {'overlay_sha256': '175906c2287e86667ea7b23c829d2beecf8d62c920cabdc81579ee1cd8395206',
                                                                                                                                                       'upstream_sha256': '3cebcee3fa339e3b98deacae8cb9a5570525e003d8823368d304d904ba9ceecd'},
                                                                                       '.agents/skills/codebase-wiki/vendor/archify/bin/finalize.mjs': {'overlay_sha256': '8eb3fbe4724962e1bd02a9e47a54315c87697167f99500fad49cd8ac65886f64',
                                                                                                                                                        'upstream_sha256': '766e053afaeaca8045b8a0558f50cb6b685dfe21cb9d00e7776d407d6db364e8'},
                                                                                       '.agents/skills/codebase-wiki/vendor/archify/bin/visual-check.mjs': {'overlay_sha256': '394ef7f4a5aa64592395c12f3dcbf5013f3961a5074cd8ce00e5c2a05e208469',
                                                                                                                                                            'upstream_sha256': 'b921fb7fbd826b487d6560324a75c933e26df24970bf5f992809b41c18c9b14f'},
                                                                                       '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/atomic-output.mjs': {'overlay_sha256': '3e0031540454442120046a54c53c39e56feb231264fa2a3ad25ac53523d4e58a',
                                                                                                                                                                          'upstream_sha256': 'f804d66d1801ac2dadc9d0a4c334645cfbb7a8cd1a7de112ddfb952c056a580b'}}},
                                                  'codebase-wiki': {'added': {},
                                                                    'replaced': {'.agents/skills/codebase-wiki/SKILL.md': {'overlay_sha256': '9ee38deea04c2403ab0d9c6af7aa810cc49720da5c3d33f11dddae28f5ea82b4',
                                                                                                                           'upstream_sha256': 'e3e08f4b5b4ca444869a271f105269fd588a2fa073356946bb569bb38b599cbc'}}}},
                                     'payloadSha256': '4e71420bab93f60c34b6867eb81f2170357f1a55b44981cb1ce28bd7cf2c0060',
                                     'profileHashes': {'group-instructions.md': 'a0d87d69442db3fa64918792fbc9f6672a988c86e03e929eedbd8c7612cd43ee',
                                                       'legacy-cleanup.md': 'ab8ff42786a77c18dc0d530225f19d8c16a1f900f77b72b867595fcc1d75ac28',
                                                       'profile.md': '7d8ce36e5c57191f266a3a35794e8360939472405e147bad5b837e9470f08722'},
                                     'skills': ['codebase-wiki',
                                                'merge-reviewer',
                                                'output-style',
                                                'release-reviewer',
                                                'security-reviewer',
                                                'wk-build',
                                                'wk-goal',
                                                'wk-plan',
                                                'wk-project',
                                                'wk-verify']}}},
 'repository': {'agentBlockSha256': '043dc72eb74788d3f64049c8ae6272f522a1da024850fef992a2b065abd24265',
                'bmadFiles': {'_bmad/_licenses/LICENSE': 'e24aa0eac38f8ccfe4a27854741efa48825c5c52518edb5ab7b2730b5fb24f6f',
                              '_bmad/_licenses/TRADEMARK.md': 'a0faa2e51f1e3434731239dbaf447a8a67d02c21d70e393d05fd8d35a8cb0648',
                              '_bmad/_workflowkit_wheels/jinja2-3.1.6-py3-none-any.whl': '85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67',
                              '_bmad/_workflowkit_wheels/markupsafe-3.0.3-py3-none-any.whl': '3216189a34a734835937300bb1ed0c7f0da925cc32c1dc8c1398001c9caf177a',
                              '_bmad/_workflowkit_wheels/pyyaml-6.0.5-py3-none-any.whl': '457b3ea3d6a57cf9db436c2cbac1a5aabd40d21e8cf4cee795638bdda0a17c04',
                              '_bmad/config.toml': '5b1ba8bcb71725d4f2e4c5331f39502bfa944e4e2f0c9f34b194685c7ea29d9b',
                              '_bmad/custom/.gitignore': '973b03a33f142c22cf9b65be285bebadd85790b6b55be04637d2f8c716f58fab',
                              '_bmad/method/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                              '_bmad/method/scripts/spec_lint.py': '633778fdd3901320573633e203beaae7ea19708c471a0095428b204782dd0b08',
                              '_bmad/method/scripts/tickets.py': '5d29d13c9f117a7fc1da0473f73083d8090820a4797122f41f93c7d9791b4e27',
                              '_bmad/render/.gitignore': '240a3e0d37d2e86b614063f5347eb02d4f99ca6c254de6b82871ff8d95532a7d',
                              '_bmad/scripts/bmod_utils.py': 'dc9d53277fa3ad48626a75b3ce47eed67384d0c127da1fed0ff235187cd7ea0e',
                              '_bmad/scripts/config_utils.py': 'b49145a92b17429db6f849d3570fcb4e916b781b076cd68671ca46f577e292bb',
                              '_bmad/scripts/detect_env.py': '13fe4dc3aaaaa6559b67dc1a7796e18ed6e622abe2a98dd66347a2c882eb7edf',
                              '_bmad/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                              '_bmad/scripts/knowledge.py': '5f727246a9d01e3c00318c94d37f013455b9be6af88635435007aad7c84e37df',
                              '_bmad/scripts/list_templates.py': '5ad9164ed396fc8382a67ea3f86ea5d7737db5cfcd86a3dfe73692441899ff84',
                              '_bmad/scripts/render_skill.py': 'e9f598afb5284f217d3f4a69927d14f41e9f61235a6fffdfe28661e66adf0988',
                              '_bmad/scripts/resolve_config.py': '52ddd2699d2777f3250bafddcb8eb1979b64ca2b23e908ccfe7fda31e5ca682f',
                              '_bmad/scripts/resolve_customization.py': '272a16082e13e69fb63e78895c5459a7e0a5244809af8092cbf4a76000567a73',
                              '_bmad/scripts/roster.py': '1694c771f564b248e2e7d981b53509f68529598f4bb0b2c21552a62aa6dc5e1f',
                              '_bmad/scripts/setup_check.py': '5e47a7255e7a478d335f0b41a130bf6adec2482f9f6662467ea478cb27530121'},
                'capabilities': ['adr',
                                 'archaeology',
                                 'audit',
                                 'bmad-entrypoints',
                                 'bmad-workflow',
                                 'functional-exploration',
                                 'ingest',
                                 'lint',
                                 'merge-repo',
                                 'query',
                                 'release-review',
                                 'security-review',
                                 'synthesis',
                                 'visualize'],
                'files': {'.agents/gitlab-workspace-kit/group-instructions.md': 'faa177679ae94d665748e71f5541223399f50718909ac37ed1f95a576db249e2',
                          '.agents/gitlab-workspace-kit/legacy-cleanup.md': 'ab8ff42786a77c18dc0d530225f19d8c16a1f900f77b72b867595fcc1d75ac28',
                          '.agents/gitlab-workspace-kit/profile.md': '7d8ce36e5c57191f266a3a35794e8360939472405e147bad5b837e9470f08722',
                          '.agents/gitlab-workspace-kit/references/bmad-entrypoints.json': 'da97342a19cd2cbd01b02dc6c653d6d8c8441fb1534835c08e6cb123d4863d0c',
                          '.agents/gitlab-workspace-kit/references/bmad-execution.md': 'ea07f47bcefc8fbf20b0076c4c6dc627281fd7501a64184cb26c25a23cf4aabe',
                          '.agents/gitlab-workspace-kit/references/review-launch.md': '1d41e6e4678a3fc10598d35c65e45f8cb7891716b03b4c1cc22cdf2a154823c3',
                          '.agents/gitlab-workspace-kit/references/reviewer-execution.md': '1dffbd31a1f4fb75eb90cf81ba0b846960e1ec5bed0224a7d1761002e3e95593',
                          '.agents/gitlab-workspace-kit/references/workflow-group.md': '7581d754a8e6735716c48ec13ab61c4068ce81d56ee9b3a7d508457d2093aab0',
                          '.agents/gitlab-workspace-kit/references/workflow-repository.md': '2a73d1487c3efbb78487d5874465361eabfe592dfb81430a45f9d00d24b15d80',
                          '.agents/gitlab-workspace-kit/review_launch.py': '7fa04df2a94c0ba474e3a3c270b190188dd383687b92480c25479dc4e674b51b',
                          '.agents/gitlab-workspace-kit/run.py': '90e479f198f331cb007c96701656e188dc9f8a25a1bfaea73f5fc7bc4ba154c7',
                          '.agents/gitlab-workspace-kit/runner-capabilities.json': 'ac948e93316136a9d0cca4ed1212d76d166278ed5816234977cebf05da7da27d',
                          '.agents/skills/bmad-advanced-elicitation/SKILL.md': '0d584d6933ec65f8984fb4abb9671c3afae0d4004dbfd0f0f2f93a8eb054e9b7',
                          '.agents/skills/bmad-advanced-elicitation/assets/methods.csv': '632153f1c7193c7bbb2d2d89325e96d2be68d15ed29ad663c85e9b03c673d1fc',
                          '.agents/skills/bmad-advanced-elicitation/bmod.toml': 'af7b23286bfb0664db9f856caad7da95236b0873e98430380434e907d166ec15',
                          '.agents/skills/bmad-advanced-elicitation/customize.toml': 'bf8f2b469335fd7d376d61cca80b973ad8605880b61910852a90640de3e687e8',
                          '.agents/skills/bmad-advanced-elicitation/help/advanced-elicitation.md': 'e4c60e9b38245a5359329f2373240df42d23d5444c2966ecb831dc49ba58ee39',
                          '.agents/skills/bmad-advanced-elicitation/scripts/pick_methods.py': '2a74cc3e72059b94789e2aacb5c04db332e12caf6920d817e041312ea3be2062',
                          '.agents/skills/bmad-agent-analyst/SKILL.md': '89bc01b877057876b20522db2240865e4c3dcdc66f81b101ddaec27eccf50164',
                          '.agents/skills/bmad-agent-analyst/bmod.toml': '7bf45d71b9469e85920213e8ccc65d18d2b27c1fdf1870c57d49b8e65af682d8',
                          '.agents/skills/bmad-agent-analyst/customize.toml': '48d983396e77a47aa5e9aa2b85e6aa41a45b3d9c5a21849cf9e96d5da4a5a48c',
                          '.agents/skills/bmad-agent-architect/SKILL.md': 'cc9555ae77df7526ff286e4bbc4bf9199bfbdeb421b2f38a7f336635c1905623',
                          '.agents/skills/bmad-agent-architect/bmod.toml': '8e752582aea053d81ae42e3591d450bb90496dac5f0f903fe21797dbbf301940',
                          '.agents/skills/bmad-agent-architect/customize.toml': 'e411328c58d6e21bb4536bfcc002634c1962bc0845088b5e97fd575358c5f55b',
                          '.agents/skills/bmad-agent-architect/help/architect.md': '6a8b54dffeb8fac300b29c7e8f71736c41cf680c5a8e1772c9a54ece6fc4226a',
                          '.agents/skills/bmad-agent-dev/SKILL.md': 'e7fadeaa37852880b89f1f193452eabeab60ac2b61d669d7b1f970509f752002',
                          '.agents/skills/bmad-agent-dev/bmod.toml': '88dedc4ee90b88348dfceffde8cec6ae19dce16a486dfb172e92672c2a5de79e',
                          '.agents/skills/bmad-agent-dev/customize.toml': 'a4ce77d837318df5be6bd17210af5c394ed5bb51bdf8e70923064051864cd66b',
                          '.agents/skills/bmad-agent-dev/references/build.md': 'c35ef3d50c6ec9d2a0ca359c48f23f550638a4487f992fac3cedf7009bb8b03c',
                          '.agents/skills/bmad-agent-dev/references/review.md': '5f79cf18a850e18a1eeedd63e1dc0dafdc8a59fa563474a8c04cf32b5accb63a',
                          '.agents/skills/bmad-agent-dev/references/unattended.md': 'fa0446d79061ca15de345298326f744922e5e40f3da888a8c2298f4a873cc4c0',
                          '.agents/skills/bmad-agent-dev/references/walkthrough.md': '3a4107fb88df45eafc8a5edcd344bf440e94559679e100b84d40f4f1ac5bdf78',
                          '.agents/skills/bmad-agent-dev/workflow.md': '718b132142ac09a86fc9f11ce3bb42390167bf5a55e9498141e91f225896afca',
                          '.agents/skills/bmad-agent-pm/SKILL.md': '15a55fc47385c8811a73e38a0ef86c69d2de3d1c861049d05eedd11ba2937819',
                          '.agents/skills/bmad-agent-pm/bmod.toml': '4a3f684f2dd2fef934387f49271909517083c70afa50013b0e10e3bd090c886d',
                          '.agents/skills/bmad-agent-pm/customize.toml': '6949206ec9bc45018a1e91b7e7d481628f1f2fbf3091209e2e2a83ea0d2ba66f',
                          '.agents/skills/bmad-agent-pm/help/pm.md': '161d154ea6cd37b036367f421e0c44f0b6abde8b712a941e2220602eaedf8f67',
                          '.agents/skills/bmad-agent-po/SKILL.md': '187f9606aa7b6443b6842edb73c5eab0284418ac94d7256761ec7804553b4c4b',
                          '.agents/skills/bmad-agent-po/assets/bug-template.md': '9777d480569ceb99422c5d17e33c70e688d26a0001c1f5bd834a277f874ae6bf',
                          '.agents/skills/bmad-agent-po/assets/epic-template.md': 'be99520b35455f3778729671217a95e1b5b494f853c051d6b5a561ea8ae29c08',
                          '.agents/skills/bmad-agent-po/assets/initiative-template.md': '2aa7f27a732232843b01e0f7bc4a13fed8f63ab3162f178c86e20032c6124f4c',
                          '.agents/skills/bmad-agent-po/assets/spike-template.md': '82d7aad820d6d5c2bf20177305db656ae24b3151adb70363de77d4cdba4fc494',
                          '.agents/skills/bmad-agent-po/assets/story-template.md': 'fa676273b8585acda151fbd6597ca3091230db1531b7b1ebe8a249a425e9e285',
                          '.agents/skills/bmad-agent-po/assets/ticket-template.md': '85e82fe08775ada71893b60c754e5461992b6bbdaa1db48b77cbf4df28f269c7',
                          '.agents/skills/bmad-agent-po/assets/tickets-template.toml': 'f3a99ba797e9c498a92999704edd182e65e7df16bbafaff4e8f24a614976e6c3',
                          '.agents/skills/bmad-agent-po/bmod.toml': '30ad6fa56fef7f73badf7d466e6b085b3f99ad64d3a44dab73111152ecd26d64',
                          '.agents/skills/bmad-agent-po/config/github-ticketing.toml': '09d2ee6793686544652786de54d9540675f5df75aeeaed51d748831d5fc70428',
                          '.agents/skills/bmad-agent-po/config/jira-ticketing.toml': '1c35064a74e62a11586f6a892b7416abafc37d2bd9f519302c7cc68d9979367c',
                          '.agents/skills/bmad-agent-po/config/linear-ticketing.toml': '972f6ed9210ca6b16f554fd3559e65ee4219cffc2545edb86926bcbf5b47fd65',
                          '.agents/skills/bmad-agent-po/config/notion-ticketing.toml': '43673bfaf82835c5faa555e9170f532b704ef960de78d5ca3161ea9a7e40b154',
                          '.agents/skills/bmad-agent-po/config/repo-ticketing.toml': '967aa1ebc7276c32d45a947e05b1529d3039e32ccbe360a221265a5295f4fc76',
                          '.agents/skills/bmad-agent-po/config/trello-ticketing.toml': '30768cb53bcc511d6dde7cb16efc0c1d455b13651bc659f870b047403f981f49',
                          '.agents/skills/bmad-agent-po/customize.toml': '8af9d7302365d9a71e2ff29abab2751f6ef85e540f401a4da9f254f3be5741a0',
                          '.agents/skills/bmad-agent-po/references/board.md': 'b62db0e0c40ba70d3aef5d5d1fe7a03e725c9d5d9f4c78a3798a8edc386bc54a',
                          '.agents/skills/bmad-agent-po/references/replan.md': 'ff1b2e4c6f7920345d0789a0605d379dadd0bf3ae74b03f4b27056d1aa48da55',
                          '.agents/skills/bmad-agent-po/references/slice.md': '4f5113d9b78955829464d86ba217546ca44c1f00bbf2b1a59c8abf9233e154b4',
                          '.agents/skills/bmad-agent-po/references/spec.md': '0342ca8148976b047443423aa3f7ff308cf928572288f5114ba19319e080aeda',
                          '.agents/skills/bmad-agent-po/references/store-setup.md': 'dd80c510dd9cbed6f50002b61bf71f2c1165823533860749dbbd6b75fb445890',
                          '.agents/skills/bmad-agent-po/references/ticket.md': 'd535f4ebde32970ee0b038b1e949fc83458f52c4affdf2fb7627bde4e366c27d',
                          '.agents/skills/bmad-agent-po/references/validate-checks.md': 'ce6ec33dde5be465c9ee2374d688d5ff4b39cf53beb61a24486130581066714b',
                          '.agents/skills/bmad-agent-po/references/validate.md': '6572ef07889d25351a3e8c97fbc66af4d8171b4e7ca710a02a2326ffd2efc5a6',
                          '.agents/skills/bmad-agent-po/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                          '.agents/skills/bmad-agent-po/scripts/memlog.py': '6b3e0f485f72fafea2c0ed06b290a191b0a4aac748889ee2b4fd185410ff5f47',
                          '.agents/skills/bmad-agent-po/scripts/read_store.py': '2312febcff3f5e1b1148484783b16e68917ac6f48a219ad3170e14d1cf61be58',
                          '.agents/skills/bmad-agent-po/workflow.md': '11a26318947873b1fc630cbf0f59032b49c4508786963baa744c5e6074320c70',
                          '.agents/skills/bmad-agent-ux-designer/SKILL.md': '13c47cd222881a05fa8be21593ca95f561ef78270e09140df05f497eb7f2ba4a',
                          '.agents/skills/bmad-agent-ux-designer/assets/color-themes.md': '1b8f80673f24e2c373fb2863c798429318487d406004e6457e25e4d9b636eca2',
                          '.agents/skills/bmad-agent-ux-designer/assets/design-directions.md': '812f5b4198d8b146aaa98c8c3df6814875e7ecd641e8b4faa054d9da89f44914',
                          '.agents/skills/bmad-agent-ux-designer/assets/design-example-editorial.md': 'ed10853ff4e43d044423fbaf5b24741db714354c3b314a5e0dc7163d556d4ff3',
                          '.agents/skills/bmad-agent-ux-designer/assets/design-example-mobile.md': 'bae5ddfe11c4b55c3134cbd567d4fc810fea389475eb3605fedd96124fe33b13',
                          '.agents/skills/bmad-agent-ux-designer/assets/design-example-shadcn.md': 'ba189df9538b87b6fc7023be22e734c86ba97178de52e2b37a9527a9c82ebfcc',
                          '.agents/skills/bmad-agent-ux-designer/assets/excalidraw-wireframe.md': 'e59663e39d4ece59ef1009ed332889be535317f5ea2f51b382747f61cdba4ca0',
                          '.agents/skills/bmad-agent-ux-designer/assets/experience-example-mobile.md': 'bb982b1d1a14b13e72fb50d3029217a520f7f5414d1dd5fabe839614f3dcc474',
                          '.agents/skills/bmad-agent-ux-designer/assets/experience-example-shadcn.md': '5db6325799c098b99f418009053641efe253ed0925992ea2b1f33dd5f14f99f6',
                          '.agents/skills/bmad-agent-ux-designer/assets/key-screens.md': 'ac279ad18588911f60d8bff281e07effc1f59ea21ac97befce95d6466fe24c84',
                          '.agents/skills/bmad-agent-ux-designer/bmod.toml': 'cd0d1c51e5a56c8267b930223fb30ec95b95e755b2fa325b401d8986856ba1a3',
                          '.agents/skills/bmad-agent-ux-designer/customize.toml': 'c0994f45149c9bf9540db1a35cf8fe341e7094be5d283f1fe8b2bfd564bee835',
                          '.agents/skills/bmad-agent-ux-designer/help/ux-designer.md': '695342a58540ace1afad6d1ef0ae4b2810c14f01ea4cb656e65168c932826518',
                          '.agents/skills/bmad-agent-ux-designer/references/creative-tools.md': '2835c1f628d691bd00510b077565441302981dc6b40139030bd112d090f310ec',
                          '.agents/skills/bmad-agent-ux-designer/references/design-md-spec.md': '3d6d640fea03e05c47e57da211d982b25545b03f16ebe559892d274a3365d683',
                          '.agents/skills/bmad-agent-ux-designer/references/external-design-tools.md': '76292ed514ad1109fd629519aa011cbea5e77cf497b1af795981fcf836947a0d',
                          '.agents/skills/bmad-brainstorming/SKILL.md': 'f9dc4aad323a9c67b0cd46b9813a152e7e1e671cf8d82f7b6ba11ae45a6a7369',
                          '.agents/skills/bmad-brainstorming/assets/brain-icons.json': '8db86ceac6b7056f2bccd896e96b90118bafc6a2ff4b65f1f924bf7a880c056a',
                          '.agents/skills/bmad-brainstorming/assets/brain-methods.csv': 'fff112eabca1a9cb8b190f8314bc47678becc5782a2372e11c83daa0e33b6dfd',
                          '.agents/skills/bmad-brainstorming/assets/brain-selector.html': 'c8bb63bb645d6235ade3e56d0e929654e06ab63e53df91b8092ff602d8ea25e3',
                          '.agents/skills/bmad-brainstorming/bmod.toml': 'd8f72e3cdb91553bfde99d48073ccd1ddac2ca4c380b4c19daf7e2c96fdbf1bc',
                          '.agents/skills/bmad-brainstorming/customize.toml': 'd931397226f99304ebece8a02b5f5bcea0e98f2be9be1ed4d675f38a6e007368',
                          '.agents/skills/bmad-brainstorming/references/converge.md': '9316e20f2aceea9e56a86fbc7b2178048a036deacbd25aeba664e99e30aca897',
                          '.agents/skills/bmad-brainstorming/references/finalize.md': 'f463a9022bded9a99bc5bf7a6a07a61d349c2b4c3e635db2e726d7b66bfc0897',
                          '.agents/skills/bmad-brainstorming/references/headless.md': 'd649e210db8c7a0bdbd42735b947bc5059c50bfed42dfc5b51abcc6210711ac2',
                          '.agents/skills/bmad-brainstorming/references/in-chat-techniques.md': '540485fe300024e22e36dc08b1b71b6116ead28c31b79dc38d2552a18e23757e',
                          '.agents/skills/bmad-brainstorming/references/mode-autonomous.md': '80ec2843e6c2090f65994af2c36c59df6d15ca12a34377e7e27d9b1c9fe48039',
                          '.agents/skills/bmad-brainstorming/references/mode-facilitator.md': 'c18b0ce5a5a3865ff10083d900c1670cb03e6a2303afd0bdd59b66a2c349202a',
                          '.agents/skills/bmad-brainstorming/references/mode-partner.md': '08fa5aa0efb5dd65a5b72aa8800dcc77f52e00e3abb96b6c81355b02e8303b45',
                          '.agents/skills/bmad-brainstorming/references/resume.md': '74911c10e185f165c4839bfb7da123d83b62e4aacac753d0ad305d3dc110ff9d',
                          '.agents/skills/bmad-brainstorming/scripts/brain.py': 'bca80f0ba49f7fff1de17d3ffea9bc4784fa9a778c2e2bdffbbe233218bef066',
                          '.agents/skills/bmad-brainstorming/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                          '.agents/skills/bmad-brainstorming/scripts/ideas.py': '2ed00926c8e47be2eb76ea39f211a5d6507a433a2d66f18540a39a04875b213c',
                          '.agents/skills/bmad-build-auto/SKILL.md': 'cab3cc8a54e8cc55e4d012f1e4198dfeef78c18eae8455bf9d6e34a6969d63d6',
                          '.agents/skills/bmad-build-auto/bmod.toml': '2b096c39da10f6f0abb2e898990cb3e9f7eaf6abf867fa8588da309ae2cae65c',
                          '.agents/skills/bmad-build-auto/customize.toml': '315bdd8b9e9b87f0a5564e641a969f6a24be8cd2f49b8a3da8c8c6b45836b94c',
                          '.agents/skills/bmad-build-auto/help/unattended-builds.md': 'f0e28b3e56d991984befed01343445146207c95cd29764f410f1c2d6214aaace',
                          '.agents/skills/bmad-build-auto/plan-template.md': '6e0c355843a9ff163040328e7aaf816ae8fb6e9e1590dbce1db13597012062ac',
                          '.agents/skills/bmad-build-auto/references/claims-check.md': '25fb9420cad1d453d12d2a6d7eb97142fed97204513a1a9cab4ca36756e2d67d',
                          '.agents/skills/bmad-build-auto/references/deletion-check.md': '2690305265a71a83c46f3f35f2c972552d440447d9fc3e5ac20b5f728cd7749b',
                          '.agents/skills/bmad-build-auto/review-prompts/edge-case-hunter.md': '139eb942f8dde0c6cc3d9e5b6e1674596ac5deec45e698ea567e58fcd00c0dcc',
                          '.agents/skills/bmad-build-auto/review-prompts/verification-gap.md': 'a638221f32731a60670c56cf95488062eb222c298826dd54a0fefd081e87a96f',
                          '.agents/skills/bmad-build-auto/step-01-clarify-and-route.md': '3e49b0aad565c04531c18eb4a20a49316f5c930d7ed42f8a9a32a2d2dba45556',
                          '.agents/skills/bmad-build-auto/step-02-plan.md': 'cf3510f4e8c3b01b9d8a511d77fe39769db6e9163f7baf93b161fcc9eb3cee56',
                          '.agents/skills/bmad-build-auto/step-03-implement.md': '2017bc86c395fd044554e68cd50bf237a24d99b71d8098a5647697046b140deb',
                          '.agents/skills/bmad-build-auto/step-04-review.md': '4b3ac9a65d042152b183c04ce0521d78691d7255b8bc7c8cbdc3a8ced2994a71',
                          '.agents/skills/bmad-build-auto/workflow.md': '6d958740af03bb95f5d88f41d33850e4b280d4b73ccebbfd444a91dd2b556763',
                          '.agents/skills/bmad-build/SKILL.md': 'c0b221c93536e1ba45de134e60a794db0ca7db138a2a26a020fc570f32de7df3',
                          '.agents/skills/bmad-build/bmod.toml': '3dde9f5acc3c20dbf080d3832cd3a14491221fb8287c5558a67f74d9f29d2096',
                          '.agents/skills/bmad-build/customize.toml': '824ea02c3582b2298bcd76debf271438a25b302e63731d907f320ea15bd22825',
                          '.agents/skills/bmad-build/plan-template.md': '50dfa171ca862b2b5a24b4bae721dcee60a168791c713fac8d3236dda49a07fb',
                          '.agents/skills/bmad-build/references/claims-check.md': '25fb9420cad1d453d12d2a6d7eb97142fed97204513a1a9cab4ca36756e2d67d',
                          '.agents/skills/bmad-build/references/deletion-check.md': '2690305265a71a83c46f3f35f2c972552d440447d9fc3e5ac20b5f728cd7749b',
                          '.agents/skills/bmad-build/review-prompts/edge-case-hunter.md': '139eb942f8dde0c6cc3d9e5b6e1674596ac5deec45e698ea567e58fcd00c0dcc',
                          '.agents/skills/bmad-build/review-prompts/verification-gap.md': 'a638221f32731a60670c56cf95488062eb222c298826dd54a0fefd081e87a96f',
                          '.agents/skills/bmad-build/step-01-clarify-and-route.md': '076f2f6d5b286d4aa1cc00d3fc3c0991ad23761c2da12b5af7fb44c1bad25ad8',
                          '.agents/skills/bmad-build/step-02-plan.md': 'a4ef65ea13668462927703000e5786c3ff606ed08865f7bd2bb31c83e06ead92',
                          '.agents/skills/bmad-build/step-03-implement.md': 'e492fa9df4ee93b777d51bb621699d4fa8e34b9b17ac989459c59d65e7388a22',
                          '.agents/skills/bmad-build/step-04-review.md': '1b152f3f957a964f9965b33327afdfba19bc1994ed65ebbd1ffb032dfbf3453b',
                          '.agents/skills/bmad-build/step-05-present.md': '7880f7203794ffae4ad703ba6110a3347c20d31e1f47f0da188770e2c4738a27',
                          '.agents/skills/bmad-build/step-oneshot.md': 'e5224b59395175bb6219f8555e85ea01f6417ce3597bf2284f916ac27914a205',
                          '.agents/skills/bmad-build/workflow.md': 'dc1fa43c4d3353fd6f3c237f56b95301f916bacc801e01b87d049e8c3831d852',
                          '.agents/skills/bmad-code-review/SKILL.md': '23bd02f03743ad81da5326fece346b371580abf8114e9c5f377d226b8ffde1bd',
                          '.agents/skills/bmad-code-review/bmod.toml': 'f5891d406876e4dd9681408f7d304f8d75e739a0fee646ef9cafdf862b73e71f',
                          '.agents/skills/bmad-code-review/customize.toml': '075bad274929383c18034d7f6c6713e6ad61b7284d03cb98e1c8cf8f6b82f727',
                          '.agents/skills/bmad-code-review/references/claims-check.md': 'e7a26d72f810d7cc9796047574632f1a51d83118e2b112004e9fc8907145ff83',
                          '.agents/skills/bmad-code-review/references/deletion-check.md': '2690305265a71a83c46f3f35f2c972552d440447d9fc3e5ac20b5f728cd7749b',
                          '.agents/skills/bmad-code-review/review-prompts/edge-case-hunter.md': '18b23f2c4f7adc537f43156d8a03c002f86113d3f95c4a5d3dbbfa7e6766ff50',
                          '.agents/skills/bmad-code-review/review-prompts/verification-gap.md': 'a638221f32731a60670c56cf95488062eb222c298826dd54a0fefd081e87a96f',
                          '.agents/skills/bmad-code-review/step-01-gather-context.md': '9af810073f7a969eeda593dabf353986805636d5340acb5844331fd315ad3eaa',
                          '.agents/skills/bmad-code-review/step-02-review.md': '78a3faf2ec9daea7e1c268bedd95436595496ff0dc63bf9968d059deab98dc3c',
                          '.agents/skills/bmad-code-review/step-03-triage.md': 'b89c1a1a7f2a445a556d05a73e939625638dfbdae98f6ab72038fabf81998171',
                          '.agents/skills/bmad-code-review/step-04-route.md': '58d348763fb29edd83a34f55b02a378e9a14873f897ee85373f8c1c4f9ec8ebd',
                          '.agents/skills/bmad-code-review/step-05-present.md': '1879e10653e5a4d20af0152d3d2ec4dfffd4454571be897d2f19e6eb520de165',
                          '.agents/skills/bmad-code-review/workflow.md': '837472401b7354b26eb5506121e2823322ff62b08416529259432208e796b760',
                          '.agents/skills/bmad-customize/SKILL.md': '240d536d5f84f9be628ebb36b7b3e23ae03603d9da0d5cbc3c4658509fac6c43',
                          '.agents/skills/bmad-customize/bmod.toml': '24f44ff34f66846897e45591d1fbfb34e3aa6dbf4196aa4ea978c7e241dedc58',
                          '.agents/skills/bmad-customize/help/customization.md': '150970a6195a76e5e7c262991df5525676d6000922632857502cb42200110c86',
                          '.agents/skills/bmad-customize/references/central-and-rules.md': 'a6732ea16f64ebca511475e687974c7d5f07fbce5de48483d7b139ce54d5702f',
                          '.agents/skills/bmad-customize/references/document-templates.md': 'cb93631b5d1172be9e30f3af982649f309f1b32a5686702329a09d983665ba66',
                          '.agents/skills/bmad-customize/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                          '.agents/skills/bmad-customize/scripts/list_customizable_skills.py': '991a2b169c4e47bf6bf084a02021b14d31ef77d7c99c86146c6194dd388e4814',
                          '.agents/skills/bmad-deep-recon/SKILL.md': 'd617c7f2d85b0cb0d5bb41deba5f2e894459ec2718f4cf009c842962be1ee2bb',
                          '.agents/skills/bmad-deep-recon/assets/codebase.template.md': 'b731cfc0e2d70c32b5686e7cab3322cc820de4c37884e65ac3aba20f9709c433',
                          '.agents/skills/bmad-deep-recon/assets/research.template.md': 'e70f1881dd4e0f8606c74180ef824142b7c98f94c0581f9ce925772a529c2aa8',
                          '.agents/skills/bmad-deep-recon/bmod.toml': 'ada4064af32314f9520b9b8b61c9fbd9a6a09982f5d7c566e209ff092673645d',
                          '.agents/skills/bmad-deep-recon/customize.toml': '8c8020b41c6d230e639148d1bd55a8554f8abc96f7ceb77cb4595d4620821c87',
                          '.agents/skills/bmad-deep-recon/help/research.md': '236e8dd98cc7dda6a78d7910b5be7fa06febde563d6180f3365bc0c05d247d34',
                          '.agents/skills/bmad-deep-recon/references/codebase-analyzer.md': '8bffe26e92ea22eb9ce615f97ac2059fde6d92e7053c66f2ab7592ec42d6ab9b',
                          '.agents/skills/bmad-deep-recon/references/codebase-historian.md': 'd7bb7b94d88353b6e9a3e7e48b7684fb4d8925cd80100fdbaa2a9cdc9a3b6493',
                          '.agents/skills/bmad-deep-recon/references/codebase-locator.md': 'd13f460af2bac97e5142aedcd3fd0e39b1e52e20ffe5b01df1e60407ffc5c66b',
                          '.agents/skills/bmad-deep-recon/references/codebase-verifier.md': '67b9b8aac2132c9ee9a6c744d7dc77acdb5df844dc7a2026b22926d87920a94e',
                          '.agents/skills/bmad-deep-recon/references/codebase.md': '9d3f07da083eec5b54a4356c9974007dbfef68b1552b8dcd28e2bb7f70a5db83',
                          '.agents/skills/bmad-deep-recon/references/draft.md': 'fef2f65ae96cfa0fbb735dc663adebf2f1193a8080059c47c75d00d6888fb2bd',
                          '.agents/skills/bmad-deep-recon/references/finalize.md': 'd29584a8efe4031bba6a5db4494f9682f07c0712d1101d796f2213d180a70ad0',
                          '.agents/skills/bmad-deep-recon/references/html-briefing.md': '3b2aed1f29d725d40f65c0231faafc70ba576e17acb10df0ccfd95952a63af65',
                          '.agents/skills/bmad-deep-recon/references/lifecycle.md': 'd3ddfdc1d4a0270e5a85d85c7b0466fd19ef72c4867169b0415a5e70357c4065',
                          '.agents/skills/bmad-deep-recon/references/process.md': '43775d2a11f7380bbae401b9853d84144aaf2bfc7f437835fe38f9081a1f0ae2',
                          '.agents/skills/bmad-deep-recon/references/run.md': '88d5c807a37d979cd469e668f8407f1db061443a1e3c31a8f93d3385bb1cfe44',
                          '.agents/skills/bmad-deep-recon/references/selection.md': 'da7fbd157e11e86eff3363639feaabfe3e4257e5381e8a4464df848ec9a95ae0',
                          '.agents/skills/bmad-deep-recon/references/synthesis.md': '5ff19f5b5e8555b736c62fae9ab71b8735480bfab9fdd2ff1bac21f0170cd5e4',
                          '.agents/skills/bmad-deep-recon/references/verification.md': '08559d3b917326ef35e5c97b9e4fc0ea1bfa4ec2f2f4e1c79e8dda0b26721929',
                          '.agents/skills/bmad-deep-recon/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                          '.agents/skills/bmad-deep-recon/scripts/recon_kit.py': 'de3b2a1923e85dea0e49fed22c1f5255a17870c1ba0b49cf257a9a41fcd6f329',
                          '.agents/skills/bmad-deep-recon/types/academic-lit.md': '50a9b43b76eeb3ebc61b8586840227294723f605b0ee3f705b7d520228144834',
                          '.agents/skills/bmad-deep-recon/types/competitive.md': '519749aea0145ef47a6312d44957ee29c7945c2433a54db108d8af62419293a9',
                          '.agents/skills/bmad-deep-recon/types/domain.md': 'ffc3a8e2254a2f87d34dee5f5df65e3933a8ebe8923bd33ecf5a8b4dd358ae2f',
                          '.agents/skills/bmad-deep-recon/types/market.md': 'd19f819b4e31e5ec947656666e2af91f6d1ab34d30c0ec19594a7c2928c6bf1e',
                          '.agents/skills/bmad-deep-recon/types/technical.md': '75cc8040ef5d6dda816b734b024606e49a09805807c3c238f0e41bbdb71fb6e6',
                          '.agents/skills/bmad-deep-recon/types/user-voice.md': 'ecc64e97faa398d6b4a0baddb0b37c8734023d35a59f993ac0d80ab2143a6742',
                          '.agents/skills/bmad-facilitate/SKILL.md': 'e3ac6fadf1ce49a965b5dd2974557c0b5d389f25e8420748448e54df7ecde6f1',
                          '.agents/skills/bmad-facilitate/assets/rubric-document-template.md': '154ea092b283eb3779bfa90079e41f647d7a4ba56a909b1080cd19ac6fb2285d',
                          '.agents/skills/bmad-facilitate/assets/template-document-template.md': '4a895a5679fbfd69240c048ee3be0751a3cfeca6c75774c16ac689ce22de271b',
                          '.agents/skills/bmad-facilitate/bmod.toml': 'ebb8de2382d5a600cb09b68ed8aef524212970bc87d136fb07ad14239a2b9928',
                          '.agents/skills/bmad-facilitate/customize.toml': '69eff484fcf222e675f57d60369dc9b88fa4ce13aafc5c4484919e6596be404d',
                          '.agents/skills/bmad-facilitate/help/facilitate.md': 'b5b588d180613cc986144665081c701cd91d428361f41994d3b75825c5013ac9',
                          '.agents/skills/bmad-facilitate/references/finalize.md': 'b2863aad3692182b73a7dc939d86aa7f44f526f88c9d723180979fd48a602788',
                          '.agents/skills/bmad-facilitate/references/headless.md': '28b2c1ce9a672c725ef29ce490fbf1b6334f536c118794e9f9fbe8b97b8a6e8a',
                          '.agents/skills/bmad-facilitate/references/rubric-general.md': '6d62f83e7e9114af42fccb278115e7e8406569ebd4e4726ed4f53bc370dbcba6',
                          '.agents/skills/bmad-facilitate/references/update-validate.md': '7c1d1f17029845fd4312194ad7e32112034fe8a37961797aac07b94c4e11191a',
                          '.agents/skills/bmad-facilitate/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                          '.agents/skills/bmad-facilitate/scripts/progress.py': '98221a916cad48bcb4dea2e9d873040b8de4e34e07a03842dc9f02045b485bee',
                          '.agents/skills/bmad-forge-idea/SKILL.md': '707d0a1853dcaa0469f759c118a60e36bf9b6f2c265e7a37409cc28608f9ae5b',
                          '.agents/skills/bmad-forge-idea/bmod.toml': 'f68fe338aac647f989a5db8ee4d4ddc487846ffb482db38b2a4fe65e60a37710',
                          '.agents/skills/bmad-forge-idea/customize.toml': '622facc6c47fa6eaec537b15c304992605cb0f41b0dbb18645722131b805be56',
                          '.agents/skills/bmad-forge-idea/scripts/resolve_personas.py': '07e4ef124c0a63158090dee1ecd010e8e24fb158a5815749563dad19982cbebb',
                          '.agents/skills/bmad-ingest/SKILL.md': '38252e83a56b81210c203a42e6aceeddc5cf4776e08034dd3c8e4390a9168f7c',
                          '.agents/skills/bmad-ingest/bmod.toml': 'bbb5da8d86178b0c879927502eafabb6a04203e700afafcd3008c4f6df8277d1',
                          '.agents/skills/bmad-ingest/customize.toml': '8ec1b2b436b6246ca43a0aad8705265905fc36b60b4770487411be338b89f8ff',
                          '.agents/skills/bmad-ingest/help/ingest.md': '2c440880d7e9256b3c015b20f35a8835c3811e32edbcaceced21fb929033acd2',
                          '.agents/skills/bmad-party-mode/SKILL.md': 'b3744ad9a3aece716f8a15e186b65d516077aa8c74f77e3af3701e11cc3dc9cc',
                          '.agents/skills/bmad-party-mode/bmod.toml': '81f678fbaad85d2de56ed1a7acfabbf569dad86185089031e58a0475d18422ab',
                          '.agents/skills/bmad-party-mode/customize.toml': 'f9796691ce03d1108394da824fdacc6b148cf48fed2cdeaa2f9bc5f266df1ef5',
                          '.agents/skills/bmad-party-mode/help/party-mode.md': '0491d0637f6d23c94b4c79055cc04663cc560af34ebd1bd8021b2ba6f65675df',
                          '.agents/skills/bmad-party-mode/references/create-party.md': '8f4ae6f618bc885b8ef0c27e3b3e5e92001ea3a9742b1ce4f71f807ad2abe16d',
                          '.agents/skills/bmad-party-mode/references/mode-agent-team.md': '586f9489a7a9ae83e3dd4b7928afcd25195b07ab51364173504494ec1bd0063d',
                          '.agents/skills/bmad-party-mode/references/mode-subagent.md': '8d6b2fa61657f348898d51da51c74f92ce5eb38652edd5dc5a2ce67b34d1fb8a',
                          '.agents/skills/bmad-party-mode/references/party-memory.md': '02063394bfb3f1d8a7a43e77262d109b87eaa86530e6487e87db11f6871d0869',
                          '.agents/skills/bmad-party-mode/scripts/party_memory.py': '44679148e25fa47b072855ee1dbd1327b25f5862a55589a7798a0881d9f451fd',
                          '.agents/skills/bmad-party-mode/scripts/resolve_party.py': '46ec2ef67b63441d7c76e4e453f8b569ff4eac4751aef55622a910707a3cc10f',
                          '.agents/skills/bmad-project-context/SKILL.md': 'a1d426ccfdc6a589d511f16ebb95bcd0e85172cae86a8d6137cf0cd53dd18960',
                          '.agents/skills/bmad-project-context/bmod.toml': '67f1bcfce0b4db0341775e031d4b1a6ccbafc1cdc71e6fd2ec235cde2958d377',
                          '.agents/skills/bmad-project-context/customize.toml': 'e3f65326f45b189e72f5a3f4722aaf60655aeafe78a7aeabe5908d02348b8eec',
                          '.agents/skills/bmad-project-context/help/project-context.md': '0f9b72d57bfc41713482a8257fe6906ce954295b692f93c82d12ca38bdba1233',
                          '.agents/skills/bmad-project-context/references/best-practices.md': 'cc98e9a4f21a70e15c9170a2caa2e1d4da3be1c84ab7f827cd43df001e36b512',
                          '.agents/skills/bmad-project-context/references/template.md': 'e1554c4109f012ff3dcf92f72441bc831b4f0253bd7d77274946965952e731c3',
                          '.agents/skills/bmad-qa-generate-e2e-tests/SKILL.md': '7ffa87548242079270acf0ccdd978aafd2930e70bf7e23ede3720a4ed1334109',
                          '.agents/skills/bmad-qa-generate-e2e-tests/bmod.toml': '86579730403b2698a2ce2f9f9db94219df6004c2d8fbd992efc0cc2ed9d40112',
                          '.agents/skills/bmad-qa-generate-e2e-tests/customize.toml': '66b768b4f5bc6eee5b0fc54b5ffd17fbb2a95e70a9385c48eb76caa1456acb1e',
                          '.agents/skills/bmad-qa-generate-e2e-tests/workflow.md': 'f8e4306f9a8ee19a97ef5d501b970de334f87422f7046fc417cd633640200a8d',
                          '.agents/skills/bmad-retrospective/SKILL.md': '5ad3e706d1f243302cd809e78b9f440cea3e4e158b7fdf4a5af79ce1cc703ec2',
                          '.agents/skills/bmad-retrospective/bmod.toml': '72ddc659c8d5faa5f4cefbc002985f79b6ff4cebfbe918e6cdd1630885d2fb7d',
                          '.agents/skills/bmad-retrospective/customize.toml': 'fb04fb143dc57ccee0657346724f6af6d66e860aa3dafa22c0064f5a77ba04c2',
                          '.agents/skills/bmad-retrospective/references/acceptance-verdict.md': 'e0b2e8d93c7c163aa7d205109143fb66eede09f806b80ce938a238714ad720e9',
                          '.agents/skills/bmad-retrospective/references/aggregate-views.md': 'bd7d826b271f867d1dac7e3181495649735b57a7e542093ab6b744e61b82af58',
                          '.agents/skills/bmad-retrospective/references/evidence-gathering.md': '76747ffe5cc3408da055cb87a2006de14b6bb3c619c713176c4a5b6cac5c6882',
                          '.agents/skills/bmad-retrospective/references/retro-document.md': 'f16aaf5b164e4afd8fdbf42091d291711bdb50240e2a52007cd4953198510412',
                          '.agents/skills/bmad-retrospective/references/team-discussion.md': '9c744f4eca8774df39bf4a6a7b94573914ea458ad0decc01414ddaad49146cfa',
                          '.agents/skills/bmad-retrospective/scripts/git_evidence.py': 'b1c7ceb936ede23b9606bfee06aead8bf7185da8945e2ee192ece46d50121522',
                          '.agents/skills/bmad-retrospective/workflow.md': '397d0eb97c80599b380dae8e2e4d4253310b8eab8a3179ae4802764b2d3a0f77',
                          '.agents/skills/bmad-review/SKILL.md': '86db5554acf07ac4006de4f2b20bf0d563e9327b6494484ecdff7bfb974e74cd',
                          '.agents/skills/bmad-review/bmod.toml': '3fb25f721d22e7fb863b0ebf5a86e45549c0cf705c0eaf7d0c37f017f0144bc3',
                          '.agents/skills/bmad-review/customize.toml': 'd2b68d0d516ba614885963f5817d748d5b09eac9d2e8f0b08e56ecca2b8adaa9',
                          '.agents/skills/bmad-review/references/editorial-common.md': '59dd86b02df64b714c7d174f471a99a6986b217008e7577fa363f6c1440a84c9',
                          '.agents/skills/bmad-review/references/lens-adversarial.md': 'f04181ba5958d3b52acd49d0f762085e887e72722857346b192ff1f275a03a06',
                          '.agents/skills/bmad-review/references/lens-edge-case-hunter.md': '615135ca2c388cba8e546c006c1a19198471267f8a7cb9cad5eb7cc5d688c2a3',
                          '.agents/skills/bmad-review/references/lens-prose.md': '5d54b690479664f83cf322067fc850bc0a54c7ba75f92d302075044516b8ba36',
                          '.agents/skills/bmad-review/references/lens-structure.md': '5a6a0a2f53a1dfde909fa5965873f67baa30f79c6e63bf4216b4a61021734078',
                          '.agents/skills/bmad-review/references/lens-verification-gap.md': 'd8ee4cbb18b8f2aad012caa533f21ba2f3491f34381e9b21470b1e09874d012a',
                          '.agents/skills/bmad-review/references/structure-models.md': 'd2b1cdc902d13c21d9fc6670f272bbf4add0bc00346d599e87e7e2f435c3ddac',
                          '.agents/skills/bmad-shard-pro/SKILL.md': 'cfe98707092b4040c969002e8857d77d8c7146098f9840c07c6b0214af9af86d',
                          '.agents/skills/bmad-shard-pro/assets/sharded-note.md': 'b986f128c031b17f2f28620d128c137502f30c0fbefd5766147f9c0c49495420',
                          '.agents/skills/bmad-shard-pro/bmod.toml': '08f7f303e2af76da8a0e2b92c89ec51551204e3d660af0d2e30013c293725f8d',
                          '.agents/skills/bmad-shard-pro/help/shard-pro.md': '12e7cb873bd5bd79dd4129e69406f71f4494278283594cd7a1a6014e7735cd30',
                          '.agents/skills/bmad-shard-pro/references/update.md': '39a2b705569f4d79b93d599be84080e26cc4d57dc22f732b758631329e07422c',
                          '.agents/skills/bmad-shard-pro/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                          '.agents/skills/bmad-shard-pro/scripts/shard_tool.py': '5cf87f8f0150949ff4330372671bf229e2904fcc263a2ad3e41dc5bfb7ef51af',
                          '.agents/skills/bmad-walkthrough/SKILL.md': '15a002f975441bbd57ce6f6dd458729955ebb9c2bd603b74954919690557e1e2',
                          '.agents/skills/bmad-walkthrough/bmod.toml': '8a80e4bd73d51acf2724a56f248dfd097aea056e3a157aa0808540a74b02034e',
                          '.agents/skills/bmad-walkthrough/customize.toml': '303ed2eb857f07adcd59328916f5402cd32b0b39a201c90dd92090da1587ea9b',
                          '.agents/skills/bmad-walkthrough/step-01-orientation.md': 'dbc29d319e8981815a3515e6afa0dd12e72949996d75979b86d26bbebb5c111b',
                          '.agents/skills/bmad-walkthrough/step-02-narrative.md': 'ee601c9a034c48e18269678cda5aeee1d669bd878bba3ff820e5fbf762f5940d',
                          '.agents/skills/bmad-walkthrough/step-03-walkthrough.md': '81202306ae40b04944278355c59cb15ea077df0bd5f1848e2f95c450ef7232a1',
                          '.agents/skills/bmad-walkthrough/templates/log-template.md': 'd7b7aa7cbea9e02202b8c8fd5d7f0bed7223df1fd65bf1a2327ed39e784b02b0',
                          '.agents/skills/bmad-walkthrough/workflow.md': 'ce7ea4fdf6cb3bc4345518be62ea2f20ab2919552c57c4275c95d5178ec06e6f',
                          '.agents/skills/bmad/SKILL.md': '87e6fc3434193aa91c9a245ba8f41fded10bd540b3c7bf169478211effb69165',
                          '.agents/skills/bmad/assets/config.template.toml': '10118c70f2bdf724734fb67aa4c0db9127affa3e8f48c38452d9d7756d5676a3',
                          '.agents/skills/bmad/assets/model-catalog.toml': '5518c68145cc0ec0314495ad1e6ce2b0b15d344858ae1d25063474cabfaf824d',
                          '.agents/skills/bmad/assets/modules.toml': '6327b94e976d5f2e42e6827c9ce5e2e5204adb03a526b958355c42ac95fab753',
                          '.agents/skills/bmad/bmod.toml': 'd50c3a98fb1833f08faf31261ae1bae506aa1fc5383d043c7d8684545dc5a506',
                          '.agents/skills/bmad/references/help.md': '54c4e5c153d09dcbc69aabeafce10bf6fa9025ef5b88372934180c3de7fe329f',
                          '.agents/skills/bmad/references/initiative.md': '214b71394a689a0519c26c1ad10086ec34df1f3a22e8e960ff82d72df77ae7ab',
                          '.agents/skills/bmad/references/migrate.md': '423e90111d159e8b4416c615eaeb1f50ca158a9d54a20d06758f335eb639013e',
                          '.agents/skills/bmad/references/setup.md': 'f06566105352cb886232bee48096a6f511f72c9d6620d151f7c22c1bb92609e0',
                          '.agents/skills/bmad/references/tutorial.md': 'e963b5ed2b982bbb5ecc0d9261cce9200c46e9b1a2f72195717586e7db9649f3',
                          '.agents/skills/bmad/scripts/bmod_utils.py': 'dc9d53277fa3ad48626a75b3ce47eed67384d0c127da1fed0ff235187cd7ea0e',
                          '.agents/skills/bmad/scripts/config_utils.py': 'b49145a92b17429db6f849d3570fcb4e916b781b076cd68671ca46f577e292bb',
                          '.agents/skills/bmad/scripts/detect_env.py': '13fe4dc3aaaaa6559b67dc1a7796e18ed6e622abe2a98dd66347a2c882eb7edf',
                          '.agents/skills/bmad/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                          '.agents/skills/bmad/scripts/knowledge.py': '5f727246a9d01e3c00318c94d37f013455b9be6af88635435007aad7c84e37df',
                          '.agents/skills/bmad/scripts/list_templates.py': '5ad9164ed396fc8382a67ea3f86ea5d7737db5cfcd86a3dfe73692441899ff84',
                          '.agents/skills/bmad/scripts/migrate_v6.py': '373e6b46cbf8d323f779d3ca964ddf60174e2da3b69aceb759533be2b1fe6634',
                          '.agents/skills/bmad/scripts/modules.py': '466d5d8579b05cdc99e151ba984a4eb52ab11261b5319b945e30db2ad75e5438',
                          '.agents/skills/bmad/scripts/render_skill.py': 'e9f598afb5284f217d3f4a69927d14f41e9f61235a6fffdfe28661e66adf0988',
                          '.agents/skills/bmad/scripts/resolve_config.py': '52ddd2699d2777f3250bafddcb8eb1979b64ca2b23e908ccfe7fda31e5ca682f',
                          '.agents/skills/bmad/scripts/resolve_customization.py': '272a16082e13e69fb63e78895c5459a7e0a5244809af8092cbf4a76000567a73',
                          '.agents/skills/bmad/scripts/roster.py': '1694c771f564b248e2e7d981b53509f68529598f4bb0b2c21552a62aa6dc5e1f',
                          '.agents/skills/bmad/scripts/setup.py': '696b3e7027c501be3ba37b864b0144728eb1ca78897123e30c5fff255021adb7',
                          '.agents/skills/bmad/scripts/setup_check.py': '5e47a7255e7a478d335f0b41a130bf6adec2482f9f6662467ea478cb27530121',
                          '.agents/skills/bmad/scripts/stamp_release.py': '18b6569e84ec32fda15cb8eba9aeb8e0da697e6d7f31f790898b09439724544f',
                          '.agents/skills/bmad/scripts/startup_check.py': '24c642b5c3b9ac76339df392388e175f71fd8cb3b3ac00a2ee0068f1be50675e',
                          '.agents/skills/bmad/scripts/validate_manifests.py': 'c1d649d226350017af0914b1da506b5d9c5df9a8c7608ae4fb93087dd24ac5b0',
                          '.agents/skills/bmod-core-tools/SKILL.md': '152c613e91276fdd88affee8ca24912f8ca9fe16b5a2a8f62b260ed6f05d2eea',
                          '.agents/skills/bmod-core-tools/bmod.toml': '9e038116a43bcc90a789b9315fc6e2ede21c7e77912ca4f4fc2a870fcaa494bd',
                          '.agents/skills/bmod-core-tools/help/modules.md': 'f37b13106e512e8b85de092f425ec096c3cb8280259ff5ef6eaa7fdc910fe4ef',
                          '.agents/skills/bmod-core-tools/help/routing.toml': '140ed3851c250d6851dffd72754f09c202642329eda7041e457a4e101baf4c6e',
                          '.agents/skills/bmod-core-tools/help/team-adoption.md': '92878a5b0569d6f1bfe65359ac943e75dbcc0252cf0a1efcc2c9c7c72381a165',
                          '.agents/skills/bmod-core-tools/ingest-templates/template-document.md': '74174f4937e9aec9aa910b50f4806493278b410697de8a585064cdb36ed45871',
                          '.agents/skills/bmod-core-tools/ingest-templates/template-meeting.md': '55ed8cde3744f10368c1287d0a0b48c8bb9b0cbcdd208164cd09e06ea3d0b062',
                          '.agents/skills/bmod-core-tools/ingest-templates/template-one-on-one.md': '614366cf5fdafbd546366633b1c37c69f63ca591c9da65fd03578df41b433ba4',
                          '.agents/skills/bmod-core-tools/ingest-templates/template-thread.md': '4e9a90d343c7bddd4bfae9a7a8ef1f36f1ca4ddb8d271906437ea15a5a7431f1',
                          '.agents/skills/bmod-core-tools/ingest-templates/template-voice-memo.md': '18f7ac7c5c724eac142febda725b97ad09c4a5be7b2a0bb180f83a11ae9c7f2a',
                          '.agents/skills/bmod-core-tools/retired.toml': '67f15f4fa6782969fc7ec4b9ce91074330a88f580e5e5795bfb78b715cd60e70',
                          '.agents/skills/bmod-method/SKILL.md': '8d242353f7f6b457442ccf1bd99efe88d66fe7c5882b372ad4122caa7279817d',
                          '.agents/skills/bmod-method/bmod.toml': '7a136d7618aec0418a304ab4248911ef106e4bb899b389daf07e48cf99d7584d',
                          '.agents/skills/bmod-method/doc-templates/guidance-method.md': '363510b76e76cc0c9e783708b8addab37d526333bf5156f83d9487d216650a5a',
                          '.agents/skills/bmod-method/doc-templates/rubric-agent-readiness.md': '3cd5e42f79752ce0b3e564439fdc2af3aaf29bcd8dc2bfddc18add278e5db565',
                          '.agents/skills/bmod-method/doc-templates/rubric-architecture.md': '10e30adee1cac6bbdba2c9e8cf598939d25067dd37fe7bca2145c6278514169a',
                          '.agents/skills/bmod-method/doc-templates/rubric-planning.md': 'a4284a830ba4cf76677f127896130527e761c57811a52c09e1833955686d9ad8',
                          '.agents/skills/bmod-method/doc-templates/rubric-prfaq.md': '00a5b02f86a8cb42a88bcd25bd94815743ab3ce1913eb7ad84ca9bf71e19ccb5',
                          '.agents/skills/bmod-method/doc-templates/rubric-ux-audit.md': 'e4fe8441aa6e7b955dd755f476b246be1129dd226a158512dcb12b1f81185b4d',
                          '.agents/skills/bmod-method/doc-templates/rubric-ux.md': 'fdae3cfb6cb6f8aa74f8fe10bca0696c134f41f64797360b6748d2e3655d5abd',
                          '.agents/skills/bmod-method/doc-templates/template-agent-readiness.md': 'cde193563ea447328bfde40c858b0b96d85266ffa7bee01c83947ae0fccb0575',
                          '.agents/skills/bmod-method/doc-templates/template-api-design.md': '23969084bb137ae47042895ca66644c1290da6b94c3bf5e602d872010d66a6d9',
                          '.agents/skills/bmod-method/doc-templates/template-arch-enterprise.md': '58eafa143bbdd9220297e2e31609685d73ce1f64e22200f00bc6e5072b2cf535',
                          '.agents/skills/bmod-method/doc-templates/template-arch-epic.md': 'e91b1075021c15fe4f52940c0cc16d5e65124c8b3606a7e8323c574b8981ae97',
                          '.agents/skills/bmod-method/doc-templates/template-arch-spine.md': '887a76ff4b1d0f23623cfd73bcd8f895272ef486224646aa83b41be92416a952',
                          '.agents/skills/bmod-method/doc-templates/template-brand-identity.md': 'efe5a509e6534f9286807b3bf160b9021a493c40ab0ff9f55969bee59bf2c55f',
                          '.agents/skills/bmod-method/doc-templates/template-brd.md': 'a509dbbb47f0fd6faf9a6d7298c33f9ddf5f92d40dc5e6df0b38b2e806c7050e',
                          '.agents/skills/bmod-method/doc-templates/template-brief.md': '7a5fd4c91cf094780183e63154dada99819a45c896652c501a12562ab7d56ab3',
                          '.agents/skills/bmod-method/doc-templates/template-business-case.md': '24619c07e62a5a9b9d80fb68d0f1472a4ed33a4ae113264b30c23221e320fa36',
                          '.agents/skills/bmod-method/doc-templates/template-charter.md': '87a092da0e9a2795ed2600f937062d3c93e24f0b2a7bd0a3c0d4d58068d6a2d7',
                          '.agents/skills/bmod-method/doc-templates/template-decision-record.md': 'c574d37e00fc040d19ab49ec4d05f302ef6a789d1e531ecc2daa2119aece1f79',
                          '.agents/skills/bmod-method/doc-templates/template-design-direction.md': '2cfc1b96e74b9660362d097812da2cba17321b9e42b70f951c4b69e773601479',
                          '.agents/skills/bmod-method/doc-templates/template-experiment.md': 'b8e66c612743cb9de3ebaff2a5872226f2fcef6219b2bd03c7fc6f58f5874b1a',
                          '.agents/skills/bmod-method/doc-templates/template-launch.md': '36b70ca9f09a0d5d395cc0624a1fbd02dd08346e44fb2462951ec6057be67960',
                          '.agents/skills/bmod-method/doc-templates/template-migration-plan.md': '274c4190fef116e596e8c26c10b373cc7d7694e37922bbc64cfa616da4547e99',
                          '.agents/skills/bmod-method/doc-templates/template-narrative.md': '5aacd99e8ed55755ead75dc1148c9a414ba02508b1daeff4772a0d012be9e04e',
                          '.agents/skills/bmod-method/doc-templates/template-opportunity.md': 'd1f8700d6f805e4328bb42513cf8ea9ffe9e89d8b1c3009e8ad3ca273fafa811',
                          '.agents/skills/bmod-method/doc-templates/template-pitch.md': 'eaca6165909c38a22053d1117f36fbdc21fefa6a2498be804a67581a7cb41bfa',
                          '.agents/skills/bmod-method/doc-templates/template-postmortem.md': 'fe22b0c213d192eea9c3cc4834a1452b227e0cbd3fdb439b63bbaebdd955b723',
                          '.agents/skills/bmod-method/doc-templates/template-prd-epic.md': '11b3fbb13f62c63141b053fb573243f815ae4e5ba819e7fdc60a3fbea0113063',
                          '.agents/skills/bmod-method/doc-templates/template-prd-program.md': '086d64f255004326cc2ff2245771d098adacdbab5519c23b87048a691bb01ca2',
                          '.agents/skills/bmod-method/doc-templates/template-prd.md': '7646ca1c8d03d4270770a4884b0a22860287b4863e7e1d9479c28229ee9aee54',
                          '.agents/skills/bmod-method/doc-templates/template-prfaq.md': 'b72634d424c3d9287abc87d27c03910d314e13de8b6d8269abaa4fc443149e8f',
                          '.agents/skills/bmod-method/doc-templates/template-production-readiness.md': 'b305d03341cfc94424b78155a5349f2500e0515988f803aeb276bfa39853c358',
                          '.agents/skills/bmod-method/doc-templates/template-prototype-plan.md': 'f9fad90d76a41807c2d787d16ef3bcfacc8fc00154a2b89f79f2ea30f8de15eb',
                          '.agents/skills/bmod-method/doc-templates/template-security-review.md': '67bd6c806822d70da4d508c393630cf20562592709728ddc51c053126aef2a8d',
                          '.agents/skills/bmod-method/doc-templates/template-solution-design.md': '5bfa1b9d6e0aef3829546f885520f9b0d45ed8103df36b5af08a76d9eb746414',
                          '.agents/skills/bmod-method/doc-templates/template-srs.md': 'c07749564c5a21bc795ef6d344c88e60babc22bf9abbbd7baf12000ddd06bc89',
                          '.agents/skills/bmod-method/doc-templates/template-tech-evaluation.md': 'a09f6fced66e24d171cb8cf476c9fa318c80852fb8ab0240f380addc8aa5c9d1',
                          '.agents/skills/bmod-method/doc-templates/template-trigger-map.md': '476da7b196fcf972df2030aa0567773f4a31047e8ab2a739cbb700a0e6f6ed10',
                          '.agents/skills/bmod-method/doc-templates/template-ux-audit.md': 'bc118145dc4e98f76d3ca8193ae5ceb8eb46950b3c701ef5e046211c32214b6e',
                          '.agents/skills/bmod-method/doc-templates/template-ux-epic.md': '15c65a6879f5c224989dc9e1961ff3ab984efd0b4dec9d1c082bc44806f56d6a',
                          '.agents/skills/bmod-method/doc-templates/template-ux-quick.md': 'ebd6ac88d8ba0bb3a4ad154fb8434a92b808eecaba567af294e06158f46b36a8',
                          '.agents/skills/bmod-method/doc-templates/template-ux-system.md': '598b52737883160ef5ac37480f79c30a317cef361210e7743d12e8d80fd154ff',
                          '.agents/skills/bmod-method/doc-templates/template-website-design.md': '69fe121f166fd11db2dab71a4975a06ec242e86006f233eec1e93e087e7df75d',
                          '.agents/skills/bmod-method/help/altitudes.md': 'ce81795d4c1f924d2ba499beb77cab3a7a1a28cc2b94a922d06e4b14128e4ab5',
                          '.agents/skills/bmod-method/help/analysis-skills.md': '8c5f8d52fcbaee70ff5509370c28d3ede7a05084f432ebe92ce496ba6c2c04d3',
                          '.agents/skills/bmod-method/help/artifact-lifetime.md': 'e1148491b9ce1671ccb89601d065260042176ea913dfa47d8ece0ce0d8ef17d0',
                          '.agents/skills/bmod-method/help/epic-sizing-and-inception.md': '128227338bd2a0e5898e216429e73ad755d52c34154d1e82745e869f713d4289',
                          '.agents/skills/bmod-method/help/greenfield-vs-brownfield.md': 'b0940c7699a1cc7f5e207664c2b18964297e64bdee228ba6dad5ba8c043cd665',
                          '.agents/skills/bmod-method/help/implementation-skills.md': '8690e26902d9ff1c4d664765f7e692f1ec2b2ffa5baebae35233cb6a7fa3bdbc',
                          '.agents/skills/bmod-method/help/monorepo-and-polyrepo.md': 'a57c89b21041b384a9f6531aeac1a8c5a160e60f0fd6b3a9d3df65ff33080f20',
                          '.agents/skills/bmod-method/help/multi-engineer-teams.md': '2711283bf4a6e95fe41f28f9f22fb0a05b89ba8456f2ec7a401e567ee4417d64',
                          '.agents/skills/bmod-method/help/planning-skills.md': '12908f4e515b1a24a3ebc16356efa0704ef927a21ac935cda40484e8c6a7ece6',
                          '.agents/skills/bmod-method/help/preparing-a-repo-for-agents.md': 'b138a8dc8821d54831d6a8355a159d96f591f193523922d96c361ef970cadefc',
                          '.agents/skills/bmod-method/help/prototyping.md': '8371fb746cb3d93d55f2957b2e2125da985843fa11f4cd6f19f7cd5c79ece65e',
                          '.agents/skills/bmod-method/help/review-choices.md': 'e90c3105d751aaf289e0e6eb57ffba588366e131a88fb4334409e1391dd36cb5',
                          '.agents/skills/bmod-method/help/routing.toml': 'fc32cd8f92002b79b6b99ae589032079b76798f136490a086947dfc930a48d08',
                          '.agents/skills/bmod-method/help/team-rollout.md': 'b3bec87d558767d3ceb999191487ed88923693ad05e73ee2e48e061f06d639dd',
                          '.agents/skills/bmod-method/help/ticketing-and-epics.md': '33c53c6d6246f08711f048091bc5d7d11980ac4263aa91d9c4ce1f2f6b0f39af',
                          '.agents/skills/bmod-method/help/ticketing-setup.md': 'cb7bb095dc5bb49c8736b0984d5ef1b1a2dc4e815fcf61a76e7c4900f2b84bd1',
                          '.agents/skills/bmod-method/help/v6-to-v7.md': '4302313be2190bed7d0a0fe6439ca2e357a9ffa2bfbd5095cdda34714bd8ba7a',
                          '.agents/skills/bmod-method/help/validation-skills.md': 'd03eb16aca7034fb9ba38fcdad8b1dad540f4e7867e7938518fff82fe710d859',
                          '.agents/skills/bmod-method/help/why-bmad-and-sdd.md': '2fa70eb74580e47383dbc2791c610a6ff7c815a3a3a53026327d857c845557b6',
                          '.agents/skills/bmod-method/help/working-in-an-organization.md': 'a4a691b54a874a78fc08859e1acfea1624ad665c06d971f0a2e14f8ef2c7d761',
                          '.agents/skills/bmod-method/ingest-templates/template-discovery-workshop.md': 'e3700acc6d796d5fa271a5d84144da91f4932d2925b98d0bb8d4020fd03f94d6',
                          '.agents/skills/bmod-method/ingest-templates/template-retrospective.md': 'e51eced3cb67fd058b22b64eaac8d6f87a701f20b9180ecc644fadb2c26449d7',
                          '.agents/skills/bmod-method/ingest-templates/template-sprint-review.md': '04456689af18f58fea8aa632232b27edb9b594cfb6789fdcbb11a10eb0a4f3e4',
                          '.agents/skills/bmod-method/ingest-templates/template-standup.md': 'bba65a9f82ab193328fc6c6e855036492de8eac181b02bc3731d56e2b84f78fe',
                          '.agents/skills/bmod-method/ingest-templates/template-user-interview.md': 'f0c04b1557e0eb3d5156d6d2507ad19def26decc59775291fdc1db809c5fe9de',
                          '.agents/skills/bmod-method/migration-1.toml': 'efb611e30a9f976332a5b072814166a0f0972dad9c857abd8dce48c73c437440',
                          '.agents/skills/bmod-method/migration-2.toml': '32921ea00dd1648ece93b8ab4e57b073da8eb620357dcbd2ef2586e7083df667',
                          '.agents/skills/bmod-method/retired.toml': '181ba4ef41ded1f5e9c32d610e69e622ebdc3dfb98afe918bb208128484ab266',
                          '.agents/skills/bmod-method/roster.toml': '74a2bc5183ce7c45f9662c1521c461e61ed098d66efa16f2a3aa53646e16c4d0',
                          '.agents/skills/bmod-method/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                          '.agents/skills/bmod-method/scripts/spec_lint.py': '633778fdd3901320573633e203beaae7ea19708c471a0095428b204782dd0b08',
                          '.agents/skills/bmod-method/scripts/tickets.py': '5d29d13c9f117a7fc1da0473f73083d8090820a4797122f41f93c7d9791b4e27',
                          '.agents/skills/codebase-wiki/SKILL.md': 'e3e08f4b5b4ca444869a271f105269fd588a2fa073356946bb569bb38b599cbc',
                          '.agents/skills/codebase-wiki/VERSION': '179a5390966e85c2071a87c1b31de13df67460665196f6529f8c4986842f81e5',
                          '.agents/skills/codebase-wiki/agents/openai.yaml': '9271764c5926e0b6bdbdb6dc3c85b993239457af0fd8afb1bf5d4eb5ff69f16f',
                          '.agents/skills/codebase-wiki/assets/adr-template.md': '997ef0b94714ec9f4f55eb76c5b8f90f1b8a662e12f6e0d003c1ed8bf7abac76',
                          '.agents/skills/codebase-wiki/assets/architecture-template.md': '08989136ce9397b67a20e42da1dbc19087e5e0af56f1d6fae2d40f691e00de6f',
                          '.agents/skills/codebase-wiki/assets/business-process-template.md': '53ab7f3ffdbf2be82ca91e40b002368d2540831cd0220e600dd79b50bb98fac3',
                          '.agents/skills/codebase-wiki/assets/business-requirement-template.md': '836f1ebef48394332042215fb93936011df339d577b5bdf2c9313402aef4fbb5',
                          '.agents/skills/codebase-wiki/assets/business-rule-template.md': 'd96d6350067d39325e5157713fad7cb01cb679e1b59686138bc695ca4cd73351',
                          '.agents/skills/codebase-wiki/assets/code-audit-template.md': '30fdb37c64cf1993315ef970e73ae722ef6cb8ec4981a2c4f5449f22ad062340',
                          '.agents/skills/codebase-wiki/assets/dependency-template.md': 'a8a0938561f73b2d4c219078f19f3e073892f8ba037b5ac8ac54877e465fef6c',
                          '.agents/skills/codebase-wiki/assets/entity-template.md': '3b5fb91091cfabae861f7eb392a7fafd1c99881f0f81041641b4ec026e0d8a81',
                          '.agents/skills/codebase-wiki/assets/index-template.md': '9e3cda87423d6b864a1c6a3fc17d6c62c3496df83f3cb559af350cdbed1a2ab7',
                          '.agents/skills/codebase-wiki/assets/log-template.md': 'c972b51bd8960efbae76fd22b803c341f18ad5589eef336d828d1d37d531472e',
                          '.agents/skills/codebase-wiki/assets/module-template.md': '143f3ddc4940701781bbfe50a33038937e538691924acc824cec02e1b98ec435',
                          '.agents/skills/codebase-wiki/assets/overview-template.md': '82326001b3909f49eecfb477c65f9b33535c5bdc2c7958014f03a8a152481ccb',
                          '.agents/skills/codebase-wiki/assets/pattern-template.md': 'd67e94285fc7f12b2840194762358f8b105e9a1c3319a5624bcfbb619cfc9594',
                          '.agents/skills/codebase-wiki/assets/project-function-catalog-template.md': '8d7814175101eda405d599de0a53f7b2edc7f27f839c7d6853dfc9d955604d35',
                          '.agents/skills/codebase-wiki/assets/synthesis-template.md': '45bb257325b139ffe54f2094f13cd364dd5ee96a535434462b5a8d0b199aebbf',
                          '.agents/skills/codebase-wiki/assets/target-agents-block.md': 'fffd323ff097f56cff42569c3a583abc5834ac61e619c68116acdcf39402168f',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/architecture/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/decisions/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/dependencies/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/entities/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/guides/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/index.md': '86343caab1719ffae12c8e5d90ad49dbab4b9061aabce8c3b419d9346e46eef1',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/log.md': '8f4d65c7c434ca6882fbe0a499cf16447b45adf7e343d8e0a91ccef964a9e4d4',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/modules/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/overview.md': '75bb18d2cd3c907f52ce3659ddd8c453dceb3308d99641e178facef42faa146b',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/patterns/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/processes/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/requirements/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/rules/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                          '.agents/skills/codebase-wiki/assets/wiki-starter/synthesis/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                          '.agents/skills/codebase-wiki/bin/tgrep-manifest.json': '7e33ba32fd52af6c6ea03f3023d4487d79a7d2823c7e63e3232ca3c0737b6f69',
                          '.agents/skills/codebase-wiki/bin/windows-x64/LICENSE.txt': '968a3f0abba37c91bc9d62164072c706d07db794e38b804cf1fa519d90d3547c',
                          '.agents/skills/codebase-wiki/bin/windows-x64/tgrep.exe': '9b90e4446e2cbf05e1da086547501e35d7b32f0f6d5f687548cf270b07fbd9d7',
                          '.agents/skills/codebase-wiki/capabilities.json': 'fc61c7accb20fe6e0354933d04b636642078c9a7b00c9abd2c5fb1fd90986a3a',
                          '.agents/skills/codebase-wiki/references/adr-workflow.md': '24c21d699fc1463c9a285fa5db1fa159a7d89b2b9f3277b52433ffb948a9644d',
                          '.agents/skills/codebase-wiki/references/code-archaeology-workflow.md': 'c511f7c9fe41bcbfb20255c5089f5808f1e524e9e5d0d52a0a5e2caca89e7b22',
                          '.agents/skills/codebase-wiki/references/code-audit-workflow.md': '9bef581dd0bc308290d74e1a6d711f60c6a3fdbbc45fce7aa6824e7755f35c83',
                          '.agents/skills/codebase-wiki/references/follow-up-actions.md': '5a2ba02d617b9564cdd3b086188984f0a28bfbcf05684108597eafa3afa70c82',
                          '.agents/skills/codebase-wiki/references/framework-maintenance.md': 'bbe3f935e423e8cb1dc709f1c5545683964e4788719237b8fe0238985931799d',
                          '.agents/skills/codebase-wiki/references/frontmatter-spec.md': 'e7cc98ac570ac970ad81a5df73ec418c9d24f7997061fd87b0bd1c54c04d568e',
                          '.agents/skills/codebase-wiki/references/functional-exploration-workflow.md': '92c329bcda0c4b33be6d91a189af7960d100892fd033637248f49ddf78ddb93a',
                          '.agents/skills/codebase-wiki/references/hooks-specification.md': '00831172e2d8ec47cdc7290bcebc7ff8dd2fbf2ee6adb82e8e0d5c9bd8d1e9f4',
                          '.agents/skills/codebase-wiki/references/ingest-workflow.md': '36c6510d8d44bc0616f4c42ddbfef115077109bf8587fb44814a12bdbd38221b',
                          '.agents/skills/codebase-wiki/references/install-workflow.md': '9055f2635b05cf634f2b57bc2aabbd8a00db77f01ce159af7cb32019f9179a1f',
                          '.agents/skills/codebase-wiki/references/intent-routing.md': '5397e36f7a3ac894834ed1b41bf9ee3f12191e952aa8753c3039e779b1d690ab',
                          '.agents/skills/codebase-wiki/references/lint-checklist.md': 'df4ad401ca80defdd942e77be7a46775c299538cdfb5f38f164c6387cf19a7b1',
                          '.agents/skills/codebase-wiki/references/log-operations.md': 'cb6515a4f541a687d59a5be5bc2cc74c256680cfc5d1cef4a0c151402589e1d1',
                          '.agents/skills/codebase-wiki/references/page-types.md': '0f1291deec1baa754ea515d2658e63755535698bf3612f0e56b07b46379818f8',
                          '.agents/skills/codebase-wiki/references/query-workflow.md': '398ac7d90864a4af6a0fdc2a1f1dae848f09f56bda38325cbacd1e20dba0d9f3',
                          '.agents/skills/codebase-wiki/references/resource-safety.md': '08c30065346a7e5f1bc3152a791b046295cf5c93a69ff6c2e8a5b8e3a7906e05',
                          '.agents/skills/codebase-wiki/references/source-discovery-workflow.md': '59f206a3bdb5a4a7aa5f7ea0d05c7e5209d90c6f2857dbac634d10ff1ae55126',
                          '.agents/skills/codebase-wiki/references/synthesis-workflow.md': '9c90da619f8fc1f269b6a89b7bc62d2a7a4cda6043614b327a95efefd65507cc',
                          '.agents/skills/codebase-wiki/references/visualization-workflow.md': '953c733ef3853557fb8060457811cd789df73ecdb199234995f52f35851459e9',
                          '.agents/skills/codebase-wiki/scripts/adapter_checks.py': 'a6addad72aecc8edb2af7710e9a2f2d1fb98df076594934cacd16efb955d72e6',
                          '.agents/skills/codebase-wiki/scripts/bounded_process.py': '9fda0fb823a51b237a21280a05b32c915a8c182bf9c875af7d64d94429ec2355',
                          '.agents/skills/codebase-wiki/scripts/check-dual-entry-sync.py': 'a2a57b8207e434da32af330f839e6643896ca4481887f1ad1cd7259a39def799',
                          '.agents/skills/codebase-wiki/scripts/check-stale.py': '8d7fca9adfbe022804d4d65ace275f3560de2ede0eeb119dbda30e345e84ed94',
                          '.agents/skills/codebase-wiki/scripts/doctor.py': '6dabfe61c62b32b506b2053d1b259d2de8d0999b6baebdd003fa0473d79e13cb',
                          '.agents/skills/codebase-wiki/scripts/explore-functions.py': 'e176afc053ced17ff6323b2cf3b2d68bd92375dfba87dc3bfa515ffb3372e644',
                          '.agents/skills/codebase-wiki/scripts/frontmatter.py': 'a33b588e1f06e1d69ac77ae7e51061e5df1c441d658d9c4a5a86f9f4a54b4368',
                          '.agents/skills/codebase-wiki/scripts/functional_inventory.py': 'b89a0085b422469f4a96e0fe1f690992b2e38cdd332d86fc597da3d7dfa6d3f5',
                          '.agents/skills/codebase-wiki/scripts/hooks/common.py': '5bbbd3a7e3ba44fe62eefec748cefeaed6758c1e68d4f2d3e6d56f9d9708b5be',
                          '.agents/skills/codebase-wiki/scripts/hooks/wiki-log-reminder.py': '0584845d838a85f3664ed11383b359a9c7ba5c70b7c5d7c56f26f13d18b86813',
                          '.agents/skills/codebase-wiki/scripts/hooks/wiki-session-init.py': 'a79658b36272347132c7e91ddb2669e67e89b3b53af1679e9766dfe237a9a782',
                          '.agents/skills/codebase-wiki/scripts/hooks/wiki-write-guard.py': 'a1fdde87fd5cb6c301f33694c552fde2ee4868de1c896be8a17a004657e93e74',
                          '.agents/skills/codebase-wiki/scripts/ingest-coverage.py': '3b3e29d693fb76503a42362dbc1106bd1598da47ed0ec8ca6c334ad5738182d1',
                          '.agents/skills/codebase-wiki/scripts/ingest_coverage.py': '6e8f8d22ef2ff6e9c52b911c4b5cfafd56ac1b0250c053235ce788683d453d3a',
                          '.agents/skills/codebase-wiki/scripts/install-framework.py': '746b2bf43d4f7dee731767e28632c60089b516959f14d2fa91a0c4240009693b',
                          '.agents/skills/codebase-wiki/scripts/install_state.py': '872543220828bd7b45dc710f0a73366294a7329c8c2f01b3a6780f4c7c091cfa',
                          '.agents/skills/codebase-wiki/scripts/lint-wiki.py': '8c4418f286fa0efc6baa96a9bf602eed717b8809bf2864318e6e55e476139929',
                          '.agents/skills/codebase-wiki/scripts/offline-git.py': 'f43a6328e1b218b8d091088708b65977f248ff52cbbf5b2b583c083407ce5157',
                          '.agents/skills/codebase-wiki/scripts/offline_git.py': 'bddfeeed1d9456d8a262869fd85072c6cc7c0aa13f7c07637e01b4db1bbe0a60',
                          '.agents/skills/codebase-wiki/scripts/parity-check.py': '3332564ae8bd1b24babaaf0c1283282870a23b95da01e93ad2a0226e6c7507f4',
                          '.agents/skills/codebase-wiki/scripts/project_scanner.py': 'cf003cf6b4b9740d7642e5b200a4829e2a3918c17c2cac66ba9f059486fa3724',
                          '.agents/skills/codebase-wiki/scripts/rebuild-index.py': 'b62053d626c747e6a78cca11ed47de28fec683671bb16a14240b05286733eb58',
                          '.agents/skills/codebase-wiki/scripts/scan-project.py': 'c4cbdcc36acbf8dbadfeca4537e60935a66eff1d552320612707dbde3eb1f46b',
                          '.agents/skills/codebase-wiki/scripts/tgrep-search.py': '53b2e09b18cda940301dcdbd82b68f127939113861ef76a58903af7e75e10dd4',
                          '.agents/skills/codebase-wiki/scripts/transaction_io.py': 'a2af7b97733c34616d825de37d3fb9fd670cfea02ddc86d1af95e62102f33e06',
                          '.agents/skills/codebase-wiki/scripts/validate-code-audit.py': 'eb9e1835ef6dc73aea71b95909d2e1f77fd7af7d5d36fbd34a6baa099ade53ff',
                          '.agents/skills/codebase-wiki/scripts/validate-frontmatter.py': '724652d19832bdc481c0a50bf55348907f5a1f4038ce8f077d5d5d24e99a893a',
                          '.agents/skills/codebase-wiki/scripts/validate-log.py': '8c3b8b6dcc54f2a3ce73ca977738b6bcedaa25fb3a50accd3295d02487a36f57',
                          '.agents/skills/codebase-wiki/scripts/wiki-stats.py': '73e7774695cff737dd28ab8733673b97f39f70d5a54363179086c70255922674',
                          '.agents/skills/codebase-wiki/scripts/wiki-visualize.py': 'a22e56513d2283988e37eb41be3c6adeb4c6b9dbf04f3147ab95c0389e51153c',
                          '.agents/skills/codebase-wiki/scripts/wiki-write.py': 'e2375b8085f6138b0aaec378732a9dd5635bb16261d833d593e8d93fc8ef3186',
                          '.agents/skills/codebase-wiki/scripts/wiki_links.py': '8f36eb8c15b7830216f6f4ccd758e5102489589c7fd170f171073026b35eeb64',
                          '.agents/skills/codebase-wiki/scripts/wiki_transaction.py': '45970a35b3649c872aa389783526eefbebe82a241dbc3a3a4552969a29ac5195',
                          '.agents/skills/codebase-wiki/vendor/archify-manifest.json': '980418e6284e6e434fd7b9c69105c394d7710f4f06f204f74df843d299358b38',
                          '.agents/skills/codebase-wiki/vendor/archify/LICENSE': 'b799ab081703e7821ae5096d2c1abdf14bbdc75e8ea1c4045998c36ed6db9706',
                          '.agents/skills/codebase-wiki/vendor/archify/SKILL.md': '93434ad579983f4cff639c2b7230c311e0785cc48a25b66b1498e1802be7de91',
                          '.agents/skills/codebase-wiki/vendor/archify/THIRD_PARTY_NOTICES.md': 'ae6f236bd0aef72bad196099aa8687cccff6e01cc3a60e6c32bbad688266f678',
                          '.agents/skills/codebase-wiki/vendor/archify/assets/JetBrainsMono-OFL.txt': 'c1ab7c666206842a02b35b30770dac0d7a10156ed401c9defc3f02a754d89e90',
                          '.agents/skills/codebase-wiki/vendor/archify/assets/template.html': '4fe243de7448f83d2123e987db5ec2539b662480a6e3ce3c90deb9e0c9ad11ef',
                          '.agents/skills/codebase-wiki/vendor/archify/bin/archify.mjs': '175906c2287e86667ea7b23c829d2beecf8d62c920cabdc81579ee1cd8395206',
                          '.agents/skills/codebase-wiki/vendor/archify/bin/delivery-update.mjs': '24d92f908d91ece10ddcefe979f7950f9250023813c41777022ae5d948aa8e2c',
                          '.agents/skills/codebase-wiki/vendor/archify/bin/finalize.mjs': '8eb3fbe4724962e1bd02a9e47a54315c87697167f99500fad49cd8ac65886f64',
                          '.agents/skills/codebase-wiki/vendor/archify/bin/open-artifact.mjs': 'b0ab5f37c4f4556f76040dc862744afe9d4b65f319f35e1f9b505e0344b9c409',
                          '.agents/skills/codebase-wiki/vendor/archify/bin/preview.mjs': '95bdc09c7ea2679f137bf1bf4248cdb401a54da979ff4a16d518caafeae0070d',
                          '.agents/skills/codebase-wiki/vendor/archify/bin/recover-output.mjs': 'b3f7db21b3fc5341326207c1259aa787730120f42179eff50e481b0c6ad1e2d4',
                          '.agents/skills/codebase-wiki/vendor/archify/bin/visual-check.mjs': '394ef7f4a5aa64592395c12f3dcbf5013f3961a5074cd8ce00e5c2a05e208469',
                          '.agents/skills/codebase-wiki/vendor/archify/brand-marks/README.md': '8b771a16322ce9ea47fdc00b9935e33adf0f3af608f2d735235443e15ef622e2',
                          '.agents/skills/codebase-wiki/vendor/archify/brand-marks/catalog.json': 'e1a6c555cbf8ea36fb8100a4a25824e7ab87bebe9871e450ba05b6dea3b036d6',
                          '.agents/skills/codebase-wiki/vendor/archify/delta/architecture-delta.mjs': '80f25a93c1ae6f40ebd6c066a3cfbff468fc48f258755d3740f6347a45ebe7a8',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/agent-run.lifecycle.json': '5ba36f5ce91ed428cb48b599e275424916d82b619b9a3231cbd1bbc3966fc54b',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/agent-tool-call.workflow.json': 'd67965d50872c97e4ff3476271e645bf19fab6b3ab44e111bdb44b063e3aa36f',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/archify-dev-activity.timeline.json': 'e9c8d76528e8c38a68d9a8df2499c462f6b9633292ea43bf33350546ef2fd3a3',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/archify-repository.tree.json': '970617ee844ecfb1bb792c677aa8b85688abfd2cf8ab2365dc03ea9e26e6b9c7',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/async-job-roundtrip.sequence.json': 'b8c6c52f1763ede2933c77deb8da59b3e06917bc41d27e66df896136456b859a',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/brand-aware-delivery.architecture.json': '211c126ebdc5f0124617b1067cecfb858143a1a18fd10621d01f5765c7de3b5d',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/cache-miss-request.sequence.json': 'f8486daa803fff6c295cecca4604c561fbbf9acb2e83326022b5a87639e8afe6',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-platform.base.architecture.json': '81d55a2e86fc39f6473b32dfba986a12d3b7a705a95821844865b1dc831c9fe7',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-platform.head.architecture.json': 'eb4ae056035dd3316414a5d7f6599525107b5d1af7bedbd905460ade77daf5c6',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-request.waterfall.json': '55a5f74699a0f0e44018a4a000556d43c90430b95f39accac6141af8318b5133',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/class-payment-processors-rendered.html': 'd94a3ea55770d1cd2685a7ad6bccf194acecf07b505f210ba56fd2d3307d52a5',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/class-payments-rendered.html': '40574bed3eb6ad5ecd1325f41597335676bed7242912f41ae2876af183e5a874',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/dataflow-product-analytics.html': '3ad4b3badbcd6440d1ca06ed87070e7e1ebe851840bcd8651cccd4536ac3f99e',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/delivery.explainer.json': '188cf8777816ac034dd5a92b04bf427b0f1a8dbfa0956ae072b2d4091427806c',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/deployment-release.lifecycle.json': 'e3dc105d03c1c9881160006cdace23cb5d8533803e337caf0ec287c64e775275',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/erd-orders-rendered.html': '3d0dcdda77c8436762c0b4e07c52457d5b16543cddc5e6aaf1f47d099b17a694',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/event-stream.dataflow.json': '3bdd77674282009c7c68d588cf8a3c495bc98a3be1b9c45327fd1801a6f83a23',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/example-rebuild.waterfall.json': '77d610013a5aab031df739c207b66ebc26e1740371b51da06956ecf06b5e9929',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/holiday-planning.workflow.json': 'b98354f921ca45842fed235db09fd4f19d94adc16865876f438c0d699d05e1ea',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/incident-response.workflow.json': '630be98449925d2716ecb8439f404b2bff5fe65ba905b0ad0baea6d96890c526',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/lifecycle-agent-run.html': 'c31f00939790af2b9f417d2dd440683382cd3f49c7d91d13953b5b1bebdf755b',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/locales/de.json': '77975293855578923fbbee29f478d9d84002c04d6a7b3e22cd9db8cf3fb414ba',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/locales/fr.json': 'ea1af868932eb22761094a4950b769fd0634430fe706fc4ea4335eca7f0529bb',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/locales/fr.partial.json': '8958a8354ffccce2ce63ac21b3f8a0f131086f532832445a3fe7feff02200397',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/locales/it.json': 'be8cd15fcd0311521dc8ae1f35bbcf8e33a180e20e5ce94fd0d65dec4e147e6b',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/locales/ja.json': 'bb6d66d7e1126c5c622423317a536728820d3fe686be90d0c9cc8f6ca4ff3e67',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/locales/pt.json': '8e3c6a054183e96465bd882bc23d38eafe19c0484eda5709f4e2b37e132e0731',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/locales/ru.json': 'ea673bf7156d87ac43d754839155a1a145aafa481b5de540e04d1f8d3ec008d3',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/orders.erd.json': '1777a374647084466f4d7ce3a968004be6ab70ac9cf82459b96bed7c556cdfdd',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/payment-incident.timeline.json': 'c1f535b3cc915ddd47ecd7df4e3ef02c441c8c3191daced5cf4422cff8dec95f',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/payment-platform.tree.json': '1e99f37b3845d67fa97c9a2ff33109981c23bfdb0d03ba05b7d92944dcdfc61f',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/payment-processors.class.json': '98742b997db4782981460e8110e5fba899d8500c92c086aa867c5c62c3b89222',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/payments.class.json': 'afba837f97a041e14687cbe8893523232c4afad7afd922d9b128606d1b3f12c8',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/product-analytics.dataflow.json': '8a635db9e51a5b1a8d2955b9d66f5b9a450e0a298432ce8f2e2f0be11f372e05',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/production-deployment.architecture.json': '610a5614667e8f108bdcf1769c9d7af5c3ce0fb62be3ea50550b10eb752e4bda',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/release-delivery.workflow.json': 'dbd5c174af66296caec372e7214cf4df7158b50a563508e16826b95ab8d1cd6c',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/sequence-cache-miss-request.html': '1d5900665532daa696681210023e08b95d6858c96781b4bbb26c677c301bcd0d',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/subscription-billing-rendered.html': 'b4f11e17fda7ed78ef818367f71de4898bb43eafe0a7757f26f4e1277bf16ec3',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/subscription-billing.erd.json': '89945699d92b9cc0ab91263cf38a07c350867d260eacd5d8ba1dc835fe2d22ed',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/timeline-archify-dev-activity-rendered.html': '692d8b48257e227a9ccc6a699bbbdf5a48c07cbcd08557bd8b48c1ecb3848aaf',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/timeline-payment-incident-rendered.html': '222c4995eac9e1ffcfabc1297174504f462149607ead1a281607eaaf9f73dcd8',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/tree-archify-repository-rendered.html': 'a000d17dd87414ada14f1e5039e95cb0504f7194529db336d72a2f2369d72a07',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/tree-payment-platform-rendered.html': '1f7b0a95699d6208fdaeda801cfa7e261b8ced13ac17be3de86dd5246987c250',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/waterfall-checkout-request-rendered.html': 'aaafa380d6eef4cebd8a7461ac1e7bbeb960b4d445139ce447b86af6caf6db96',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/waterfall-example-rebuild-rendered.html': '873b684dc631e1942979c5d02dfa4d789d24dc2a30a7b32abdd7df533c607006',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/web-app-rendered.html': '37b490991c6eaa483b36bd37b7886ed52fd5a10f2351131dbde8197807c07f73',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/web-app.architecture.json': '95e051b27a9e4a3307e194c0f666fca4af51470be7e2228d400ff48aea5b353b',
                          '.agents/skills/codebase-wiki/vendor/archify/examples/workflow-agent-tool-call-rendered.html': '38220f39f8110f9f0b1fdbd96fd750bd33a3750de45dc2913827e3fc30224c85',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/browser-check.mjs': 'cbbebfca2cb58cde0791f349e4f13490c0d085ce2f8653279139cf2aed334677',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/charts.mjs': 'bb49c5e8e5d6ba70a511d292dbac6a47953a010b67a8563e5f68222c7b220390',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/check.mjs': '151211edd6f1b842ee63b1aef8682cb68e6237ce3b9e7a81e09667420f2b9b3b',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/diagrams.mjs': 'bb4aae343968db5a5ad70c368ad41dcc9d2ac93f3ace02645059daf33cab16ba',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/diff.mjs': '0851a6b9715a3f277308cb88c84a5ef5fc943f09a9e0a391a573438fe8a30fbb',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/inline.mjs': 'e024b719a365077b547cb3d50ac9909db7e080ca5bde62387e5d62ead3f819f3',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/layout.mjs': '656232369fe0394e35f827c1b5295fb8f14d315e7fa53d5f16248440519736c8',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/page-bundle.mjs': '1d4fc3f65b4eb4207a0c3b86a2968310f931a9b945fcd1fc3021ce98a29f7310',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/parse.mjs': 'dd0d05672e92453b1b1cea31372792cbe03aecdd80f21e2f3aa0eda49d3be853',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/patch.mjs': 'b2721021de474431537705d696325ea01eb946e9095e8476fad1802d2fb5be4d',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/prepare.mjs': 'd8ff050738d7c858d62641b069455482814de0c4bdf7c0872d0a2a663b1b0643',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/reader.css': '20ae425a84157c2d478241250975e74fca8938b47b85c5414149710ff4a3538f',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/reader.js': '202d3ad200accd89a1484fe64610d9bc8bb4544c14c3f51522ba74f965b332c6',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/render.mjs': '415c8c0638f42abc3b96f1b105453780678f1e33a9994f844cfbe4833670f25d',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/revision.mjs': '29032cab30c03b2e4c48730f40175e0e59aa4794893c02e5ae38668776c18288',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/sources.mjs': 'c6aae2ef90b6e49d16c1ccd5cfc5351a7716b8f9150e1c261dbd6ca8b8ca9ab5',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/validate.mjs': '4e14063082b4bced482e0d2f771de5b29ef805677fcc354dfd283b9e16bd1b0a',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/LICENSE': '311bccc30de6f7b9cbfb64232bb0c911ccb2191abe316550813ae25b2c7925b9',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/README.md': '47cb1894b1d248c49b7d79590a97fba294b090a7f2bac178a85baa79f2dae0d6',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/3DKXF73K.js': '5901afffb8349d0cb095e93494e8d3f36f09497b28a9255e066c52b6ce0a6c31',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/42UTT654.js': '365a5dcd61413ed715d375c053466ef89652aaa5065214720045d22d3198d7ed',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/DKTLEL5E.js': '91864eed78a6a3cc9791d20fb9b61fd8f458c12101662883cd23e755fd2a4cb6',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/EEIX5ZYH.js': '1e097466abf989151f92368e6ff7cb463e2ae191724e307ca2d004a58126b651',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/EJ5KOXYD.js': 'cb84c22da57a11eb988d4e671b12ff17018923619883ddf49cd0b0ab270c4bbe',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/GUJTEFZK.js': 'e8584ce5872c50c6370efc1fbce911848506d84ff6fa88e4f079f412b5e2f068',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/IZOKQ2GT.js': '80d3ebe446ae5447bf88c7f01b762478f51ce8cdd6e270b90f4b58534fc363f8',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/L4LY553T.js': 'd574102b3e5499e752513c2ba75f152cd447b9f81d877ddffd37faed0e7dae16',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/MSKIJHB2.js': '94317f9dabbe5793c8ed57a298b5a68474fcca6c62ecd07fabd9a3c6f15d3e23',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/RVARI57O.js': '3dc7661b060578920eab83aafd1fa261886e7e331d44f8f5d2f34bd0804027a3',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/UKSIWDDN.js': 'c0f5a984eaefaefa550d525670624e9d426bb7280ba33fcb5f9fa8adca804fc3',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/UPTXNAXN.js': 'f2fc18109dfb5ca72ea43c7951c4ce36d20a890b2fefb2d531fa751aa9911b87',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/XTDUIGUI.js': '1ed02bff674691de6cb6ce6b3863fb021b1508f33b992515faeac876d0716c39',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/YAYTP6L5.js': '9246835c2b1544ab95dd1b89b7ce4cfaa2a89aa26873f3d52f7e4a17ef957da6',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/core.js': 'ac428c1ca244f030f363e0d0f12e623df92c1439d2a211310d1ff73f0ed224a4',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/pie.js': 'a2bc92d2f8842b476cdb8a039455493db2c71d6a4e3a1b3dc97cfc1f409056d1',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/quadrantChart.js': '9ac8fc714b3973854efdd960fb6831c973e72624bb9b0bc091ada8958794ebfb',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/radar.js': '379748e709992f9e242028ad4a1b103f75ad693a84331c8fc33df0f258a7a9fe',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/sankey.js': 'a789e591ba81fd434418a64561005caf50760f11cbaa9d4dd589e777bbfe8e36',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/venn.js': 'e4bc9943916a8ce8b07d0848eda99d38f7e8334708998a5d951acf27a5f4a059',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/xychart.js': '817de14381d9ba413dc70947824ff2538ba532c232592035a5b836094434e4bb',
                          '.agents/skills/codebase-wiki/vendor/archify/explainer/writing.mjs': '1030bc5b09f932e805f87390d8b51a1a23bc8dab2cc02068873621e26da8781f',
                          '.agents/skills/codebase-wiki/vendor/archify/locales/README.md': 'f1f59d12d490927bfdb804b1a71e76ea057f2ef8dc1d98f9aa053343e0f80056',
                          '.agents/skills/codebase-wiki/vendor/archify/locales/ar.json': '4a8d5c821a16fa94c97b68784481841c323e288d841acd84ac8415c063483a9f',
                          '.agents/skills/codebase-wiki/vendor/archify/locales/en.json': '1e8b43d8ba6d8ae75c2b393b2edb43cac5e142f33cbc2d1a2351e0e8baf9e1aa',
                          '.agents/skills/codebase-wiki/vendor/archify/locales/es.json': 'f2b971994cb9f7091758e605931b4b4959103ed0090916fe281bfb2f2e1e5cc7',
                          '.agents/skills/codebase-wiki/vendor/archify/locales/ko.json': 'b7f2be52c61e4ced665ea62bb0670b4c2615a6c706127246a44bbcffdf65f8be',
                          '.agents/skills/codebase-wiki/vendor/archify/locales/manifest.json': '9a377676b5d16f97a6a1f9326aadbb447321e9ceb5744718181796ce3dcce0d8',
                          '.agents/skills/codebase-wiki/vendor/archify/locales/zh-CN.json': '83d870452e9ff3459a3cae88be6900d9a98b268e6cfba94b608a7c10f484e485',
                          '.agents/skills/codebase-wiki/vendor/archify/locales/zh-TW.json': '0db367aec82cf92b08d4335d5ed021480801f7ae79b1e2c1a0c79b27d4eafb2e',
                          '.agents/skills/codebase-wiki/vendor/archify/migrations/workflow-v2.mjs': '0eec02057b8490afca9b093de5ea6e636c7fad2361cd28a04cf2f3e4b6197434',
                          '.agents/skills/codebase-wiki/vendor/archify/package.json': '8b4afe00581e6c08965c9dfc51fab8689989060663209f95c73cb2ab6d36e214',
                          '.agents/skills/codebase-wiki/vendor/archify/recipes/scenarios.mjs': '1e93ba15d0782be535251bfb406cf8cc056291d84d77d33ca9dca01df743528f',
                          '.agents/skills/codebase-wiki/vendor/archify/references/architecture-layout-repair.md': '6c90caa232c004fa43b8770c745b83672919deaf8909f2592a3ad5fcd4031953',
                          '.agents/skills/codebase-wiki/vendor/archify/references/authoring-contract.md': 'c7c9918ee28e213defd4cb504f0440ae366a8db4665938d2a0db0b62da565901',
                          '.agents/skills/codebase-wiki/vendor/archify/references/authoring-defaults.md': '11a2c60b31cb8a4bc19e83ff2e8351c1b5af93cfa091512e6d053a13288eaf6c',
                          '.agents/skills/codebase-wiki/vendor/archify/references/brand-marks.md': 'd6e1a6ceafd07e48f27caf01655ea642365a5416ed0543b4022ca62750b58f0f',
                          '.agents/skills/codebase-wiki/vendor/archify/references/delivery-contract.md': '0e283a418871a19c7adcc493c461ae6180e9b233f14ad95a19a9c15e109d2415',
                          '.agents/skills/codebase-wiki/vendor/archify/references/explainer-authoring.md': '722c126f05192da499f75468e9c1b3001daa4a844894ebf45a854b6687a4af18',
                          '.agents/skills/codebase-wiki/vendor/archify/references/repository-authoring.md': 'c1648fc0c1b85a3a9bfbf3a8919dfa741ff0b5a55ea310d1fcacbf6ee837e139',
                          '.agents/skills/codebase-wiki/vendor/archify/references/update-awareness.md': '16b437a47790fda48f0e74f6aa053715fb06b6e8cd1ba994d1c01ffefa12a76b',
                          '.agents/skills/codebase-wiki/vendor/archify/references/viewer-runtime.md': '7d35ef52a8f47e77e8ec827cea7c71219bf1aafa53b5ef72ad4f1e1437f882a4',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/grid.mjs': 'f6de99c32436feed3378b0ddef516bb4732ff27a89c543b50635d4d14a15a55a',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/labels.mjs': '3a0066a987d8ad20121d0f7261d8bcfd3659443a335ea5e47938e7779ae12d31',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/render-architecture.mjs': '50bf6f0748446ba99c4236e29e2e39755d5a2b8894fb598f104f7b3107063ca3',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/routing.mjs': '908ddaf85caaa2d5d4a17c0544489ad9500614914c64a1d2ee2b96c4cc9ad4b3',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/class/README.md': '33074161e184a98dbb2b65d0ee308779b216a3c97dda4dfaa2bd6e2fb2e9f526',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/class/render-class.mjs': 'e4943c1e91062aba7c72715e4887165f03908de03a1c99dc71f296bb0d1214cf',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/README.md': '3e9c8368e5aab1e686817745628d6da6e584b5009973ae1ee8e4fbea1f324ba5',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/dataflow-compiler.mjs': 'e27a9b69876927b7285ce14569d22b92e32e8173fd953184ac13a8a02408e257',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/joint-label-routing.mjs': '8d1fd73d0d6055f6c551dcbc7ea3b01e4b801216c3101b2246e4172a564beea8',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/label-capacity.mjs': '187af128f09630e512931b22bb301115d2a4d72c925cf02d3fc4736fb1846cb9',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/render-dataflow.mjs': 'befc8bdacd86c07dd0b65a4b9635632a1246dd8dae7cb98dcf6d31dde361da2c',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/README.md': '2dce4b5da474d2b1f4190d34f5f3b625e2a479460da8ee89b8dbe0481e9245f4',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/grid.mjs': '1aa4644d8ef13fdebe5adf48377c0755222a0288f6cc487faf052d7957a78a32',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/render-erd.mjs': 'ed180a39c00bec377bde0c48c8af798bb93e97d0cf006dd321a9ba14d5c50d7e',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/explainer/render-explainer.mjs': 'a646f6e5450bfcde6bd0aac23487d0f9d7feb947b307079f9a6f2df27087fe93',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/lifecycle/README.md': '42aa4d37721661d1f59babb7e6467d910c7569d8573add2679c04942f5ebd72a',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/lifecycle/render-lifecycle.mjs': 'b700af01fa3848d7dfdf492b9efaccc7b384e6ad509a75bf9ac9af2038e4efc6',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/sequence/README.md': 'd93cdf05140ae60f8a5df495da5cd5c9dc492f2338760c53626f3943454d00b3',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/sequence/render-sequence.mjs': '249689c4de5636bf7d746a04b3369f5576b91f76ea533502b313f943da4a8a95',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/atomic-output.mjs': '3e0031540454442120046a54c53c39e56feb231264fa2a3ad25ac53523d4e58a',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/automatic-labels.mjs': '3f3b63cd9cfd242968a739ca703291d7788567ec5699b5e7d6a11a4079e15917',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/brand-marks.mjs': '87436fa956c98dc9bbabf826d5f254587c1b3e7a829883f4098e04c62f4b5345',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/cli.mjs': '9df5e6efb3dddc50b72d0daf3ca9d2b611bab31c5f1076f6769bd94999c5688c',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/desktop-readability.mjs': '55ee7aba702d7883a08b6e54b39b00d5a17918a0c6bcf0c0fea19034f4de8990',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/diagnostics.mjs': '4635119e65f77f28f0a81c038642c7d7de318ba9400073f37decd59df258dcd6',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/engineering-profiles.mjs': '7e99f9d5423f66cc9ab6224da56dc2d5aa6c6faec29178034794e9db6b5b2889',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/generated-brand-marks.mjs': '0f157d229c12df6f53763a3b88684baa5803a52484c49c4d34ec40b8743beea2',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/generated-validators.mjs': 'f9e6d4f4ef5c5ab98013563c7ea1d27d58c67111832bd4167989dc0c88405181',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/geometry.mjs': '818f6c000595f11a915cce2f73b5deb1a82ececf6c578a22bee70099988ea7a5',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/i18n.mjs': '1e6601157babd70c455dcddc93868f4665e56e7e723708d95dcc791dd1b636b9',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/layout-report.mjs': '979da7226c5080cb16fb352236d5705cc79c06c15d0a3550b95963af02c63b6e',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/legend.mjs': 'c33fcb54cc5aa60d788154036daa165f85d2e06d28aa9f1d4a73705fa278de70',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/node-card-style.mjs': '80a0d473b936ee198e73cb89addd43a6344fb81da94f9fc88c53ae759cbf748d',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/output-path.mjs': '7422139101abd93493918898a97bed06f2212bfd411d3514cd229b6d57a3797e',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/owned-temp-directory.mjs': 'fb94515f8cd4b6b28799a7367745235822e2169534b8200791600ce7c3953a0e',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/path-semantics.mjs': '4ef002af9061c06634a07de6d199fd7d13e6c50561c792fd018118bf3e065f52',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/portable-path.mjs': '26130cbcdae9b9f082486aeb5feec9c5fe57905d2ed8e30c8081b9710e2e8ac3',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/repository-evidence.mjs': 'd1e14f82ba07eb4df9fb0986b4d0c02110d1eaa05a4454f33e92bd1e5dfdc8d3',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/repository-location.mjs': '344044d8240a093919894bd63278652bd01b3717c5b49fb174a6f77bea28b839',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/route-quality.mjs': 'c9cb9aae3a1623667f0490ba755bbc0ba57e5957e7ea56379d872eb1f2bb2090',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/sidecar-path.mjs': 'c23cac8bcc265a74e2920c58d0968d1ffa06c1328bdd9cfd07755d4df2f22974',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/spatial-grid.mjs': 'e728bf6a729972f95ae09e368ea370490d10ff94d49debe2fab2e9bac923ee1a',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/svg-path-analysis.mjs': '4c498ef5ba090a2d658c2ce3d80145f4cc63da9462f547b621206250096957c5',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/text-fit.mjs': 'ebd499072ef4fe31c9aabf45a01c204a9c2c142d45f087c3240673f90f477038',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/utils.mjs': 'd0e8692b8acdc6993578c5d4aeb67065effdf5bf4cf2cd127bf561c677af38f5',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/validator.mjs': 'f5cf5b9aa3623a456e9a07f0c5f08fe09a0a67d3ba356e32937c3287c75c3bc9',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/timeline/README.md': '377cb185f8ddfca2a0349d122e736a6fc832d5c8e0555039f0e0bcc4f5038c86',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/timeline/render-timeline.mjs': '125fc65b2cd2ac725a3ad655f4dcb8f14e158e21d04af72924839830181e294c',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/tree/README.md': 'c1afbcb94e026910987199776d76896b58b7947db2f94d90d1da608e44ca9a35',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/tree/render-tree.mjs': '4e2ba7d4a3f567760c3801e7439bd18fa28acfe51e581479bd56ad549e240b68',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/waterfall/README.md': '13afed9d91d02bdabea0b920c23cd6ee851a42e53d30e80042e2aee4f845ecd0',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/waterfall/render-waterfall.mjs': 'df95d32ef3b790c9b830f5e7a5741d71ae14b9f602d65db84bc60235a74d3290',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/README.md': 'd6f13218145cf373fafa6005eb718c1564a424b486253048b11d242c33c445aa',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/render-workflow.mjs': '304df0df006c44ab01ad534f34cb48cbe163f7ed2e7e2e8490dfee88827d3aba',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-compiler.mjs': 'a84fa7570341166e9190892b4ab9bd5fd1ac63290cc9ec5a48dcaaf8a4183a3f',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-migration-geometry.mjs': '47729f32eae163c05c249cc0a663949fae745a9c74fe9548c83eb361b31e285a',
                          '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-placement-repair.mjs': '3ee6e83c3a5279e1af2b06db39fd39c3348264b2daa159a94cda3e1d8de5ed7c',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/README.md': 'dcb6e86f3d1591004c669764ec62558bd01384c2e9155bb82d8a3be1c3842e05',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/architecture.schema.json': 'aef992b585a18a4016b8207254fe43a6227b0d45322a1ba95e0f69a80fc8f8c1',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/class.schema.json': '0ecfb9948563166c4f23df784d618ddd93f003ee61402a9349c5f63b0284ff2a',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/common.schema.json': '3bb6bde1122ebc1d47f73cf12400015baa0c7e5650e5780b0e89773d7ead4def',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/dataflow.schema.json': 'f01b2faafa5fd6e300f6b5045eeca70f70226552411180442d6e528dd45172f1',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/erd.schema.json': '83aef0349f3cd415a00da4ed30c7864056dc9599627e004e6b7168ad4149ebc8',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/explainer.schema.json': '9fc54042927602b1c37dd130061989f7d9a90718888ad75943275be2fd7d1371',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/lifecycle.schema.json': '151befae29a68833ba26e7848769e89ab9dc71fc5bba234a91a62307338cfa49',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/sequence.schema.json': '97af565f8b6d8fbd4b5be40ddb52f4943accab2cf4f386d695e800d367dd4f89',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/timeline.schema.json': '4a657251d454bde44ef4697c960fe7503eeb4db4e50f9540c7e2d54046dd0769',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/tree.schema.json': '65c794a1f522ce336afe787bd59adb63a81f57a5bba3ac266f2bae5c3a07b8c3',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/waterfall.schema.json': '7c3000534b491ce86b96ace528e9bd5a453ba3d14294a724da3ece4bd83b51f6',
                          '.agents/skills/codebase-wiki/vendor/archify/schemas/workflow.schema.json': 'e13a1ce3b841376c8c6f6b9cb8152f8c0c7d70a77a2960fecdfe9025de83dc25',
                          '.agents/skills/codebase-wiki/vendor/archify/scripts/check-render-output.mjs': 'dcfb6c8eccd08bd7ce4b9fc1928cd4c3a6794b49a512e0afa1aea87e1e332195',
                          '.agents/skills/codebase-wiki/vendor/archify/scripts/check-update.mjs': 'a1ed8be99a484d81964c9d66938f813fb3726690aace3e982e777ea8bca5ebbc',
                          '.agents/skills/codebase-wiki/vendor/archify/scripts/delivery-update-child.mjs': 'ec231c992ab9b548c735698f209cb350d4b137aad2a5e8cb1374e692b6b38064',
                          '.agents/skills/codebase-wiki/vendor/archify/scripts/render-examples.mjs': 'c2c99c4153cf21f0526cf3f041c1d81716017be182d404173f8961fa494e8c8c',
                          '.agents/skills/codebase-wiki/vendor/archify/scripts/update-contract.mjs': 'b6eb5e18ebea770c0a0c2cf2ba45d122d85abe61e94b9a5426602a9f84910b31',
                          '.agents/skills/codebase-wiki/vendor/archify/skill-release.json': '1ea25551e0359e547267d40e83812ffd1a7bdf7398826b65f2a2fcf1a11ba596',
                          '.agents/skills/merge-reviewer/SKILL.md': 'c3c58b490d50783d8aee0049cf2cb6c2345aa3e02b2128cd333b08cecf5f9b81',
                          '.agents/skills/merge-reviewer/VERSION': '3b2234b65d3aa488b122baba61669c187293385c0c348b8c80a775459ccea55e',
                          '.agents/skills/merge-reviewer/agents/openai.yaml': '66e231642ecfc1a94232e894c5935b21bfcc607650c8e6413740def641cfd104',
                          '.agents/skills/merge-reviewer/capabilities.json': '33790445834cebeadbc69b9ca84ee0f8ac1a71cfaef7393b927cc25890292149',
                          '.agents/skills/merge-reviewer/references/authoring.md': '7ebf2e1b43813fdc5574397f9a0351863c9543f3137c0bc06fca2b43cde79111',
                          '.agents/skills/merge-reviewer/references/contract-boundaries-v1.md': '6239cc9d2bb2f760f34f6df403aa10947e8c0a5bbb09849f2124f716f05bc061',
                          '.agents/skills/merge-reviewer/references/contract-boundaries.md': 'bf0d6cd60ce242f0955bcde694c836022f32f8f09cb85d2acc03793a74f4a0b9',
                          '.agents/skills/merge-reviewer/references/dependency-review.md': '9a3103b76aa796f9c184d8d17982c8529e5f66c7f8363cc3fc006756b4cdde77',
                          '.agents/skills/merge-reviewer/references/paging-workflow.md': '6415ff3f262e81153b725b083e1a0f9b81abfd17cb47aee5f299eab970d11461',
                          '.agents/skills/merge-reviewer/references/report-style.md': '55dd6cf690c8a07eca8351d5ac53053b31612cde5c4305e88d7a19d54a580565',
                          '.agents/skills/merge-reviewer/references/review-rules.md': '395decd126bc44e9ec91ea921deae2e5a1ad1d24205434e66e637e3c404b1d55',
                          '.agents/skills/merge-reviewer/references/runtime-controls.md': '1958e9533c34e3fbf054613a621f9d3a6752ba19b2f6ca08aacb5897c88531c1',
                          '.agents/skills/merge-reviewer/references/session-workflow.md': '4bc1c82e2ab59aaa69701c0c44abacc8c350d4fbe27ac7c88827bf64a94869f3',
                          '.agents/skills/merge-reviewer/references/usage.md': 'f0594e83ae4fd811e711e8ec462a94e1e599042e9aa2ca6a13c136adf39858c4',
                          '.agents/skills/merge-reviewer/references/workspace-review.md': '5ec4661c2dfd786a89b9efce785f9e742e646cd44d5162390b7371bdeb0e6023',
                          '.agents/skills/merge-reviewer/scripts/contract_boundary.py': '5dda86b6a17f0120594ef6a77bf8a0e8d68fd358e707a3752e44cd2f5ebf7785',
                          '.agents/skills/merge-reviewer/scripts/dependency_formats.py': 'ae885fe1b5c3efd506c43d79fc5965f0ae7591e6291178603cc60f2282f2c113',
                          '.agents/skills/merge-reviewer/scripts/dependency_gradle.py': '0be12e1b037b36c57f2d6b27aa994a93d4ee4422cec59f6536fd403f6f496997',
                          '.agents/skills/merge-reviewer/scripts/dependency_locks.py': '9bc5c8a7dc56ae2826db6898068ce821898c6ace2ea69c37634ec9eec8e3f1a3',
                          '.agents/skills/merge-reviewer/scripts/dependency_maven.py': '7c334376437db097d794dc6cff387c86f0671d49d00af1464bd624f7e7fb52dc',
                          '.agents/skills/merge-reviewer/scripts/dependency_npm.py': 'ad1b3768d8d9b46ed0cb190fe4af7daf20b554fd6491265356df32bcac279ac6',
                          '.agents/skills/merge-reviewer/scripts/dependency_nuget.py': '9435b224113b4ef44dfe1ad639c1482b28a761615f7e97c5871c669bef46f8bb',
                          '.agents/skills/merge-reviewer/scripts/dependency_public.py': 'dac97ca7bca62433f6b3f4597aa0ce979e7a897e3d36c69d0a2e7baed2e1d4e0',
                          '.agents/skills/merge-reviewer/scripts/dependency_versions.py': '9b33df08c6ba2167092cae4c4377830b650c41972970c67b480ec1f37f1fe6ff',
                          '.agents/skills/merge-reviewer/scripts/dependency_web_cli.py': 'fc0fe25f148674ee5c839425d9bb75393b92be0c50628d2b545ee15a298cd838',
                          '.agents/skills/merge-reviewer/scripts/git_network_lease.py': '374185d44956222824b89d92d73c03cfad6f9b1c433bb4a94e255a7dd97b7bec',
                          '.agents/skills/merge-reviewer/scripts/git_review_context.py': 'b8e4b0fa08c946533e30ce051c0236c9dd55d284d10e664f80585464d50ee2c1',
                          '.agents/skills/merge-reviewer/scripts/merge_parent_coverage.py': '6d692d41b19fed8d98c92e74c0024901155117b5e1bf254cd55275396bf028d8',
                          '.agents/skills/merge-reviewer/scripts/repair-workflow-lease-native.cs': 'ca180515c08e6195ffdb94320b65621326dc8e1f1e9d08af1541548d7857c53f',
                          '.agents/skills/merge-reviewer/scripts/report_publication.py': '6718678adfb1e836086e0fc12114b985c54208d8df353f140b0456d5ae60f921',
                          '.agents/skills/merge-reviewer/scripts/report_receipt.py': 'dd5a38bde66441b03cb9527286337b79c1134af0da1a863c7d946dad1447255c',
                          '.agents/skills/merge-reviewer/scripts/review_author_operation.py': '5cdba1616a81e0bf6ab71088316ef6f53ce8b1e4f637de0bb09522bef9d2017e',
                          '.agents/skills/merge-reviewer/scripts/review_authoring.py': '324ae781270e71b99cd89db6a8dd42db7d7384e269dbe893021874d4c31a1d93',
                          '.agents/skills/merge-reviewer/scripts/review_checkpoint.py': 'ff3644b39e467308b2d321cb14a6aec4a0fd4e6469a4c36e523dff21181ae8ef',
                          '.agents/skills/merge-reviewer/scripts/review_content.py': '2c6889484c3b5602f4d109e17b62f6be167a6d25d8d181d3f9e0b466a2c657a4',
                          '.agents/skills/merge-reviewer/scripts/review_coordinator.py': '7b5c2f2132eb4b356ce202361c4a07bca053aabb7dd5e55c54a5c9bf13bb4c27',
                          '.agents/skills/merge-reviewer/scripts/review_coverage.py': '3cfd8432bc9dcf757829a1233c234d00a86ac9ec2fd9378f67d9e3e2cd138e32',
                          '.agents/skills/merge-reviewer/scripts/review_dependencies.py': '2d4cfdf02388ffcdf9a186f1405bd3c733fa4ef1c90ef1eb3b7a8943a1e44f37',
                          '.agents/skills/merge-reviewer/scripts/review_diagnostics.py': 'e5c48d89fe80b26f05ea0988fad12841ad16adb65c63658fd804d861fa297703',
                          '.agents/skills/merge-reviewer/scripts/review_finding.py': 'b6c1f999dc5979f09465140b8d759ae254ae32756755a51cd138f03e358e8920',
                          '.agents/skills/merge-reviewer/scripts/review_flow.py': '72115b9d36c68363cfb60a1395d2f9d3992db7bd103939dc5ef9f0211b84239d',
                          '.agents/skills/merge-reviewer/scripts/review_hunks.py': 'a676613b871e825536f040a765f9c6787d6f27e6f20b8f85d64a0b0a183e20b8',
                          '.agents/skills/merge-reviewer/scripts/review_manifest_recovery.py': '17797b2971ad310eea344ef85c36933c8773fc5e397943aecefeba28fcf17e8b',
                          '.agents/skills/merge-reviewer/scripts/review_operation_schema.py': '54c57172518f636e60353d4180cc413c6026d5e8173c0d1ed9ff56e085e2c01a',
                          '.agents/skills/merge-reviewer/scripts/review_outcomes.py': 'c39e78bf2dd5d777fb83b210e89c279d1bb3570d33ae69ace94ad87f214e03b8',
                          '.agents/skills/merge-reviewer/scripts/review_paging.py': '50f477ac9a413e0706f0bd4925159afdd4e718c48d3617316a637a6555dcaa7a',
                          '.agents/skills/merge-reviewer/scripts/review_policy.py': '75994a43edca85100af5062d1da69adc71c3be233f0210e64fa9c0556b4ef57e',
                          '.agents/skills/merge-reviewer/scripts/review_projection.py': 'be324c2e40bd153551d2a9c24a182eae3eb38c4a6011a32a2774ee83869bca8c',
                          '.agents/skills/merge-reviewer/scripts/review_report.py': 'd4bc4bbcbc8439425ebae172d57872e5e642a3dba175b2ed6902c91cfb5a3f0f',
                          '.agents/skills/merge-reviewer/scripts/review_runtime.py': '4690a58ce65ac70e13db1dc9b2391322aa3b1e78f6f91804d1e7d1b14f8d3ba5',
                          '.agents/skills/merge-reviewer/scripts/review_search.py': '55347a057937950892852bde644b5d3778c9882fac6aa3a27335e1c8e9dbc2c6',
                          '.agents/skills/merge-reviewer/scripts/review_session.py': '11411ad1bd9fb89485d1c1d8a389b6a315d164ba37835662560a376d3e3fa291',
                          '.agents/skills/merge-reviewer/scripts/review_validation.py': '74906a08abd0dd39351c54821e4868f2b47d9b7d5b9115538e27ea283be20d55',
                          '.agents/skills/merge-reviewer/scripts/review_views.py': '8bc0ed257f1ce38b3d10b85c4444bf42391fb2b23f267aeadc3e3eb10cd33497',
                          '.agents/skills/merge-reviewer/scripts/review_web.py': '181c4ff2c17535e2176180b9de8506f80c940235222a80f9d0aee155138bd4c9',
                          '.agents/skills/merge-reviewer/scripts/review_workspace.py': 'b15d734b3a65975192b911353c43cf5b496ea40a72c71b88d0b7f410e961099f',
                          '.agents/skills/merge-reviewer/scripts/windows-lease-process.cs': 'fc3ec2b804295150b825aa1ce1ef03799d5e1dda17ab8cd0d96d7a5031508ae7',
                          '.agents/skills/merge-reviewer/scripts/windows-local-lease.cs': 'a6d5fc292d730bff9c7f4b36ad8a7e5eaaa43c58ce9124c636ed5b140ca1ab0b',
                          '.agents/skills/merge-reviewer/scripts/windows-local-lease.ps1': '82bab331d3fc26ef537c59bc97d1670e193ab61f0f2c20eb40989e42878dcc0f',
                          '.agents/skills/merge-reviewer/scripts/windows_local_lease.py': '7b6a8d45245044f767ca2fc04d9ebdb3855be9d0515007d78afca3ca8b8c325d',
                          '.agents/skills/merge-reviewer/scripts/workspace_report.py': 'a90c13055edc9b36ececf48ece32684e0be66fad91375e8c92f82b44c2a67632',
                          '.agents/skills/output-style/SKILL.md': '81242c4ade01f2fe1dba1a83cdacfb3eae9225da71d414b57f383454141452c9',
                          '.agents/skills/output-style/agents/openai.yaml': 'e12a71c6a619ca42cb29bf553959c83ee428cc3e0224e9c3890394a0a4c7c3a3',
                          '.agents/skills/output-style/references/examples.md': 'dd4ef423b59527199e5edb4de75fb0fba4e43d12704bf6d0cfa9c3dffa51c61a',
                          '.agents/skills/release-reviewer/SKILL.md': 'd600a1fed772d6106fc17f22443a834e9fc72b43b379add819a18544079cd3a7',
                          '.agents/skills/release-reviewer/VERSION': '355a2e14f6a7f2cb387d9d3b75a3550980d020ee1d005b139b62290c1645068a',
                          '.agents/skills/release-reviewer/agents/openai.yaml': '942fe9ffa49d82c5ad1380d0cd960f0d37467c8bcea99f99fde67bbe1b2acfee',
                          '.agents/skills/release-reviewer/references/evidence-workflow.md': 'c2c12b4e84cab5c445c641a5aba9c108709a79b294f28499d8d40a40db456fd0',
                          '.agents/skills/release-reviewer/references/fast-session.md': 'd3a1e7e72de26be43658a7e7022d95ed9f1cca86e8f0e5c4a048db506cb1d7d2',
                          '.agents/skills/release-reviewer/references/group-review.md': '7cbde2721a05af396a955d335fc26025a07cd8e6afc9546cc7b844ea06c0b91b',
                          '.agents/skills/release-reviewer/references/report-style.md': '4234adaa275f000632407140dc8a5c04a57e8eb1c75d62fab61ade239a35aacc',
                          '.agents/skills/release-reviewer/references/resource-checks.md': 'f95a45a24cf1187abba56146a46654db11054f8de44a780169b6246a6dd2e93a',
                          '.agents/skills/release-reviewer/references/review-examples.md': '4b52716742db6e8ddcf9f6abeb0e7132c7a3505f917955b923db4dab9d1bfd11',
                          '.agents/skills/release-reviewer/references/review-extensions.md': 'c1fc2875748ec20c176d2afe37c5e6fa7fd76021608546e133aef70f1d1ff1bb',
                          '.agents/skills/release-reviewer/references/review-rules.md': '61b36f1d04f4c6bea480c817dca8e053e762d5b62d3a23dad1594dd2abe6f7e4',
                          '.agents/skills/release-reviewer/references/runtime-controls.md': '0faca777276ae0b47eab941c2472f5c3be0971db3c65d81df8c748c63ba8bbf1',
                          '.agents/skills/release-reviewer/references/session-details.md': '4cbc07d44edc2c7e302affa4eabc38bf5926fcd307d905a44ad9410fd605109b',
                          '.agents/skills/release-reviewer/references/session-workflow.md': '4f5be844a5199339bdf5fd46750c1defe73539db51a22f9bdd6b2b8d9d62e59e',
                          '.agents/skills/release-reviewer/release-capabilities.json': '8fc329db2e2cd94251eb2ad6e046c23913f9f0a794f94fb64dc7ead70e6f3c43',
                          '.agents/skills/release-reviewer/scripts/chain_review.py': '7819d6742c7f5f8ee4f437e9741dd02f70ece93fb86e7a2080077c10317b86ea',
                          '.agents/skills/release-reviewer/scripts/coverage_policy.py': 'cc036e79496c88e018befceb407205d75b7cb4bafda71911af2959842982b2d1',
                          '.agents/skills/release-reviewer/scripts/evidence.py': '8a4bac32deace08db0c9c9150368d8bc2094fb023465a94bc7c03fa9db453c73',
                          '.agents/skills/release-reviewer/scripts/frozen_evidence.py': 'df8a10dbb0b713822be89e7c3c79d1f9a307afec101f929065293a8c08af4eb6',
                          '.agents/skills/release-reviewer/scripts/git_network_lease.py': '84422b5739531a674f6b8fb761b9769eb08dbc2ef9e7ca3b8a4acf85a9858f51',
                          '.agents/skills/release-reviewer/scripts/git_review_context.py': '64ccc40000207e4016b46c87f9a99542d0955a29fd4268181e88bab3dbc6fdd7',
                          '.agents/skills/release-reviewer/scripts/git_support.py': '4d453afb7bfe9ca1bafad1d2e41ad7c5a6d9c83f64b15841be203b7c56411638',
                          '.agents/skills/release-reviewer/scripts/group_context.py': 'dad6acceeaed516a5adf8722e74d8c0febfe597402236fb6ce3b68fbaaf2cd3f',
                          '.agents/skills/release-reviewer/scripts/merge_parent_coverage.py': '74bd4f88ce9732cf412381d52f7678f235347a278eb08b0677eec8c947980a4f',
                          '.agents/skills/release-reviewer/scripts/release_candidates.py': '9c37a73cb47cf272916914e3cdce3535bd5848968919cef94d6fd6a49d8a3687',
                          '.agents/skills/release-reviewer/scripts/release_report.py': '39f8039e395fd0961c30213d15e85aec44e781f348872f8746c6ded64bed0b38',
                          '.agents/skills/release-reviewer/scripts/repair-workflow-lease-native.cs': 'ca180515c08e6195ffdb94320b65621326dc8e1f1e9d08af1541548d7857c53f',
                          '.agents/skills/release-reviewer/scripts/resource_rules.py': '0f6b950f3314233bc927bed98fa6c4fde31da9c72b46aed031414457c077ea4b',
                          '.agents/skills/release-reviewer/scripts/review_coordinator.py': 'ebc0231c3c3510c340e3fa866c011728b75fd16442e57909288fb1acbebfbe7e',
                          '.agents/skills/release-reviewer/scripts/review_flow.py': '222fab498da0b22e3af07095e2d9cbb3cc5fa7d81a189427d3154e1dd9528ce6',
                          '.agents/skills/release-reviewer/scripts/review_history.py': '6b5646198b4b571b58a221728eb67ebd9d3685ae9e428a9c40a61c0defa9e58c',
                          '.agents/skills/release-reviewer/scripts/review_paging.py': '7547c3692a8eca3e253c5077ad2363d401b77c3f580751dde89e66d523238a51',
                          '.agents/skills/release-reviewer/scripts/review_readonly.py': 'c4c34062e04df454bcaac93a49694a9720180a353211657d253b0a023309fea8',
                          '.agents/skills/release-reviewer/scripts/review_redaction.py': '46afcd3c6fcb81105d6ef5fbf96dd33a526d9657e508e93cff535303a83b2e4c',
                          '.agents/skills/release-reviewer/scripts/review_runtime.py': 'fb8fcfcdec361518816ba8d76041ab31230a148ba6853bed82ec185833d93cbb',
                          '.agents/skills/release-reviewer/scripts/review_session.py': '8c5ffbad1eff994e72fed6801e7f775496828ffc963a65e7903ceb8ec615d38b',
                          '.agents/skills/release-reviewer/scripts/review_sync_refs.py': '694dd0d3d5037e5d2652cfe4d0e747f7fa5168164170e0ac4c86aff6bc158ead',
                          '.agents/skills/release-reviewer/scripts/review_worklist.py': 'df4b3bb3538e8ac5f23c3613e9ccfb0b0570b1466bbeb8360c1465332fb71e88',
                          '.agents/skills/release-reviewer/scripts/rollout_review.py': '64e726edbf63b70f0f186cd230a44a60eb29cce8e59e1b9e7639a7a4847d959a',
                          '.agents/skills/release-reviewer/scripts/windows-lease-process.cs': 'fc3ec2b804295150b825aa1ce1ef03799d5e1dda17ab8cd0d96d7a5031508ae7',
                          '.agents/skills/release-reviewer/scripts/windows-local-lease.cs': 'a6d5fc292d730bff9c7f4b36ad8a7e5eaaa43c58ce9124c636ed5b140ca1ab0b',
                          '.agents/skills/release-reviewer/scripts/windows-local-lease.ps1': '82bab331d3fc26ef537c59bc97d1670e193ab61f0f2c20eb40989e42878dcc0f',
                          '.agents/skills/release-reviewer/scripts/windows_local_lease.py': '7b6a8d45245044f767ca2fc04d9ebdb3855be9d0515007d78afca3ca8b8c325d',
                          '.agents/skills/security-reviewer/SKILL.md': '29e3875b127a82b4faa82ddccef6e861b7b2d09c83d52dda7f8dd72dd6e966cf',
                          '.agents/skills/security-reviewer/VERSION': 'e9dd8507f4bf0c6f42458e41aea833ad0bd3f6127272335eee9bf4d58541ed67',
                          '.agents/skills/security-reviewer/agents/openai.yaml': 'a7c353973e0dc135eec9790985a24c1ef0fb649e4cafcc433804ce264f6f0075',
                          '.agents/skills/security-reviewer/references/draft.md': 'e0cb89cbe4b1af23a25bee47ddc60966b79568c80652bbe68de7e4b48f46e96b',
                          '.agents/skills/security-reviewer/references/review.md': '46933980697517383471307ad65c4e24412ea43a3754118b72692a378cee209a',
                          '.agents/skills/security-reviewer/references/session.md': 'edc2306ff3f45f20c61b4f024f7895d4c4f19ef93edd6e7d9567f10855e7c7a5',
                          '.agents/skills/security-reviewer/scripts/evidence.py': '07b54636d8fc24c2d82dda22c1194d52655d11079ab51a62e176c8af222fc17e',
                          '.agents/skills/security-reviewer/scripts/report.py': '8fdb72145b38ae3f8c2eb6f76dee83fa3b9544f9d6ec825f1ff5083b0054e81f',
                          '.agents/skills/security-reviewer/scripts/review_session.py': '2d7797fe263e4bb7b5287e519562e36da1ea9a8e1d8f935cb95f098a58b12d0b',
                          '.agents/skills/wk-build/SKILL.md': '38a190603448bd08f41a8e2dbaa1d2a8339022a23b29d550e7f82f8736401e7a',
                          '.agents/skills/wk-goal/SKILL.md': 'f47bffa368fca6ccbd439ad7d6b82541da969bd6aaf67e0d7e4bb88a90518d30',
                          '.agents/skills/wk-plan/SKILL.md': 'a8825660a00c7ea88f0af3e52666066dccbc1e35edbef55896d5abe2a4d7689b',
                          '.agents/skills/wk-project/SKILL.md': 'd424139d0eac06aa65b8a6581ccc5ef824544511cbe573fdb637526990addca5',
                          '.agents/skills/wk-verify/SKILL.md': 'bf52cf08d3baaab36412bd531dda12517a358e41ce634a1a48638922ae2b0518',
                          '_bmad/_licenses/LICENSE': 'e24aa0eac38f8ccfe4a27854741efa48825c5c52518edb5ab7b2730b5fb24f6f',
                          '_bmad/_licenses/TRADEMARK.md': 'a0faa2e51f1e3434731239dbaf447a8a67d02c21d70e393d05fd8d35a8cb0648',
                          '_bmad/_workflowkit_wheels/jinja2-3.1.6-py3-none-any.whl': '85ece4451f492d0c13c5dd7c13a64681a86afae63a5f347908daf103ce6d2f67',
                          '_bmad/_workflowkit_wheels/markupsafe-3.0.3-py3-none-any.whl': '3216189a34a734835937300bb1ed0c7f0da925cc32c1dc8c1398001c9caf177a',
                          '_bmad/_workflowkit_wheels/pyyaml-6.0.5-py3-none-any.whl': '457b3ea3d6a57cf9db436c2cbac1a5aabd40d21e8cf4cee795638bdda0a17c04',
                          '_bmad/config.toml': '5b1ba8bcb71725d4f2e4c5331f39502bfa944e4e2f0c9f34b194685c7ea29d9b',
                          '_bmad/custom/.gitignore': '973b03a33f142c22cf9b65be285bebadd85790b6b55be04637d2f8c716f58fab',
                          '_bmad/method/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                          '_bmad/method/scripts/spec_lint.py': '633778fdd3901320573633e203beaae7ea19708c471a0095428b204782dd0b08',
                          '_bmad/method/scripts/tickets.py': '5d29d13c9f117a7fc1da0473f73083d8090820a4797122f41f93c7d9791b4e27',
                          '_bmad/render/.gitignore': '240a3e0d37d2e86b614063f5347eb02d4f99ca6c254de6b82871ff8d95532a7d',
                          '_bmad/scripts/bmod_utils.py': 'dc9d53277fa3ad48626a75b3ce47eed67384d0c127da1fed0ff235187cd7ea0e',
                          '_bmad/scripts/config_utils.py': 'b49145a92b17429db6f849d3570fcb4e916b781b076cd68671ca46f577e292bb',
                          '_bmad/scripts/detect_env.py': '13fe4dc3aaaaa6559b67dc1a7796e18ed6e622abe2a98dd66347a2c882eb7edf',
                          '_bmad/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
                          '_bmad/scripts/knowledge.py': '5f727246a9d01e3c00318c94d37f013455b9be6af88635435007aad7c84e37df',
                          '_bmad/scripts/list_templates.py': '5ad9164ed396fc8382a67ea3f86ea5d7737db5cfcd86a3dfe73692441899ff84',
                          '_bmad/scripts/render_skill.py': 'e9f598afb5284f217d3f4a69927d14f41e9f61235a6fffdfe28661e66adf0988',
                          '_bmad/scripts/resolve_config.py': '52ddd2699d2777f3250bafddcb8eb1979b64ca2b23e908ccfe7fda31e5ca682f',
                          '_bmad/scripts/resolve_customization.py': '272a16082e13e69fb63e78895c5459a7e0a5244809af8092cbf4a76000567a73',
                          '_bmad/scripts/roster.py': '1694c771f564b248e2e7d981b53509f68529598f4bb0b2c21552a62aa6dc5e1f',
                          '_bmad/scripts/setup_check.py': '5e47a7255e7a478d335f0b41a130bf6adec2482f9f6662467ea478cb27530121'},
                'overlays': {'archify-no-hardlink': {'added': {},
                                                     'replaced': {'.agents/skills/codebase-wiki/scripts/wiki-visualize.py': {'overlay_sha256': 'a22e56513d2283988e37eb41be3c6adeb4c6b9dbf04f3147ab95c0389e51153c',
                                                                                                                             'upstream_sha256': '278e2b392306145f92bef4994c01cefca7379be1eafdd040cb5a68aa3a291029'},
                                                                  '.agents/skills/codebase-wiki/vendor/archify-manifest.json': {'overlay_sha256': '980418e6284e6e434fd7b9c69105c394d7710f4f06f204f74df843d299358b38',
                                                                                                                                'upstream_sha256': '15c1b258d6958b964d4bf41f87e596e79ff5751cb438173c6b4f95bbad519509'},
                                                                  '.agents/skills/codebase-wiki/vendor/archify/bin/archify.mjs': {'overlay_sha256': '175906c2287e86667ea7b23c829d2beecf8d62c920cabdc81579ee1cd8395206',
                                                                                                                                  'upstream_sha256': '3cebcee3fa339e3b98deacae8cb9a5570525e003d8823368d304d904ba9ceecd'},
                                                                  '.agents/skills/codebase-wiki/vendor/archify/bin/finalize.mjs': {'overlay_sha256': '8eb3fbe4724962e1bd02a9e47a54315c87697167f99500fad49cd8ac65886f64',
                                                                                                                                   'upstream_sha256': '766e053afaeaca8045b8a0558f50cb6b685dfe21cb9d00e7776d407d6db364e8'},
                                                                  '.agents/skills/codebase-wiki/vendor/archify/bin/visual-check.mjs': {'overlay_sha256': '394ef7f4a5aa64592395c12f3dcbf5013f3961a5074cd8ce00e5c2a05e208469',
                                                                                                                                       'upstream_sha256': 'b921fb7fbd826b487d6560324a75c933e26df24970bf5f992809b41c18c9b14f'},
                                                                  '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/atomic-output.mjs': {'overlay_sha256': '3e0031540454442120046a54c53c39e56feb231264fa2a3ad25ac53523d4e58a',
                                                                                                                                                     'upstream_sha256': 'f804d66d1801ac2dadc9d0a4c334645cfbb7a8cd1a7de112ddfb952c056a580b'}}},
                             'bmad-runner': {'added': {},
                                             'replaced': {'.agents/skills/bmad-advanced-elicitation/SKILL.md': {'overlay_sha256': '0d584d6933ec65f8984fb4abb9671c3afae0d4004dbfd0f0f2f93a8eb054e9b7',
                                                                                                                'upstream_sha256': '83aad05206e027c60aed38b415e97056ee3fcd0be6518e044b5ca17d67d323f2'},
                                                          '.agents/skills/bmad-agent-analyst/SKILL.md': {'overlay_sha256': '89bc01b877057876b20522db2240865e4c3dcdc66f81b101ddaec27eccf50164',
                                                                                                         'upstream_sha256': '7b29244c04fc6b84bf1377289b993fbb68717709bb2b854bd6f4ac3975bdb20f'},
                                                          '.agents/skills/bmad-agent-architect/SKILL.md': {'overlay_sha256': 'cc9555ae77df7526ff286e4bbc4bf9199bfbdeb421b2f38a7f336635c1905623',
                                                                                                           'upstream_sha256': '9c243be8a96635932ca4f8488810d3c7a77f7a66414365df4309e7a3e662f100'},
                                                          '.agents/skills/bmad-agent-dev/SKILL.md': {'overlay_sha256': 'e7fadeaa37852880b89f1f193452eabeab60ac2b61d669d7b1f970509f752002',
                                                                                                     'upstream_sha256': 'b31cd392a5d4d5cdd09de8e77cce23aecbdc3c317a1ffe354a363bb82001d113'},
                                                          '.agents/skills/bmad-agent-dev/workflow.md': {'overlay_sha256': '718b132142ac09a86fc9f11ce3bb42390167bf5a55e9498141e91f225896afca',
                                                                                                        'upstream_sha256': 'b334676c40ead5540954153965f46c2858e37dbef59829d00d8ca9d42af58922'},
                                                          '.agents/skills/bmad-agent-pm/SKILL.md': {'overlay_sha256': '15a55fc47385c8811a73e38a0ef86c69d2de3d1c861049d05eedd11ba2937819',
                                                                                                    'upstream_sha256': '077ea8f0dccce9d069357cf41b2174444a30bb20d0714edec21ad5e43f5cd787'},
                                                          '.agents/skills/bmad-agent-po/SKILL.md': {'overlay_sha256': '187f9606aa7b6443b6842edb73c5eab0284418ac94d7256761ec7804553b4c4b',
                                                                                                    'upstream_sha256': 'ff41c8a09db7551358b629aa37b99a995d9dfc360f18fd93fb3f2d636ba1a5c2'},
                                                          '.agents/skills/bmad-agent-po/references/spec.md': {'overlay_sha256': '0342ca8148976b047443423aa3f7ff308cf928572288f5114ba19319e080aeda',
                                                                                                              'upstream_sha256': 'bac4b42d8af1265e7dc2053783d8a75d89f06f19967875d88f9428b05d2dd8ba'},
                                                          '.agents/skills/bmad-agent-po/references/store-setup.md': {'overlay_sha256': 'dd80c510dd9cbed6f50002b61bf71f2c1165823533860749dbbd6b75fb445890',
                                                                                                                     'upstream_sha256': '8985d0eb10b11d22e58ea48685cae9f3bc3895934c4c41f7ec8d9193cd6ff453'},
                                                          '.agents/skills/bmad-agent-po/references/ticket.md': {'overlay_sha256': 'd535f4ebde32970ee0b038b1e949fc83458f52c4affdf2fb7627bde4e366c27d',
                                                                                                                'upstream_sha256': 'ea546d65a62e0c4eba069c16ff182e9665a3bb5fc90cb709509cb14d7d914fa7'},
                                                          '.agents/skills/bmad-agent-po/workflow.md': {'overlay_sha256': '11a26318947873b1fc630cbf0f59032b49c4508786963baa744c5e6074320c70',
                                                                                                       'upstream_sha256': 'dbcae4eca2507789b9ceaf7d6c5b9fe4f2714534ee485f339184c5cb7e3483cb'},
                                                          '.agents/skills/bmad-agent-ux-designer/SKILL.md': {'overlay_sha256': '13c47cd222881a05fa8be21593ca95f561ef78270e09140df05f497eb7f2ba4a',
                                                                                                             'upstream_sha256': '87186b9315843cdd1889a1bbf8d2a3592860669532aedf441f138d6b4b40be83'},
                                                          '.agents/skills/bmad-brainstorming/SKILL.md': {'overlay_sha256': 'f9dc4aad323a9c67b0cd46b9813a152e7e1e671cf8d82f7b6ba11ae45a6a7369',
                                                                                                         'upstream_sha256': '2efacf8c287cbd845d2047276536bcf12c227d94a2b40b1a6ef8b29a938ea7f0'},
                                                          '.agents/skills/bmad-brainstorming/references/converge.md': {'overlay_sha256': '9316e20f2aceea9e56a86fbc7b2178048a036deacbd25aeba664e99e30aca897',
                                                                                                                       'upstream_sha256': '64d4c18c9311270433d09c3d7f72749c6df3b8a980be3c57072f458054b82725'},
                                                          '.agents/skills/bmad-brainstorming/references/finalize.md': {'overlay_sha256': 'f463a9022bded9a99bc5bf7a6a07a61d349c2b4c3e635db2e726d7b66bfc0897',
                                                                                                                       'upstream_sha256': 'adaeeca2b8b3ca1e07029d5df4e86183b66602eb70b96cacf60ed8dfbaf36cc3'},
                                                          '.agents/skills/bmad-brainstorming/references/headless.md': {'overlay_sha256': 'd649e210db8c7a0bdbd42735b947bc5059c50bfed42dfc5b51abcc6210711ac2',
                                                                                                                       'upstream_sha256': '3b3d228e16702e7f4411c470061ebfd9a883c589a57da64a7e1ff1f773bc46af'},
                                                          '.agents/skills/bmad-brainstorming/references/in-chat-techniques.md': {'overlay_sha256': '540485fe300024e22e36dc08b1b71b6116ead28c31b79dc38d2552a18e23757e',
                                                                                                                                 'upstream_sha256': '6a9565befd3d7790cd43c0afc8650e8237c568d6ff286f097a0974c4345ec440'},
                                                          '.agents/skills/bmad-brainstorming/references/mode-autonomous.md': {'overlay_sha256': '80ec2843e6c2090f65994af2c36c59df6d15ca12a34377e7e27d9b1c9fe48039',
                                                                                                                              'upstream_sha256': '723f5e9c342dba34f9a5c1d50b504e0335febaa754f3f124d22b30c4df87355e'},
                                                          '.agents/skills/bmad-build-auto/SKILL.md': {'overlay_sha256': 'cab3cc8a54e8cc55e4d012f1e4198dfeef78c18eae8455bf9d6e34a6969d63d6',
                                                                                                      'upstream_sha256': 'efba56c42577484a2c01a70de8d80836ecbfa25bcafa521b2989ad3c856b4c7a'},
                                                          '.agents/skills/bmad-build-auto/step-01-clarify-and-route.md': {'overlay_sha256': '3e49b0aad565c04531c18eb4a20a49316f5c930d7ed42f8a9a32a2d2dba45556',
                                                                                                                          'upstream_sha256': '128ac7616257bb67d9dcecc1727e271c1af0061222909e0162529cf0150f92bf'},
                                                          '.agents/skills/bmad-build-auto/workflow.md': {'overlay_sha256': '6d958740af03bb95f5d88f41d33850e4b280d4b73ccebbfd444a91dd2b556763',
                                                                                                         'upstream_sha256': '57cd48e442ae2a9ed92d9a64361dc870ed90168911583c86166eb9a89ea9c4c5'},
                                                          '.agents/skills/bmad-build/SKILL.md': {'overlay_sha256': 'c0b221c93536e1ba45de134e60a794db0ca7db138a2a26a020fc570f32de7df3',
                                                                                                 'upstream_sha256': '0c410608584f2dec3d30dc3e0a7c695c9ff52b36f2d1ee7c03d0e77940e7434d'},
                                                          '.agents/skills/bmad-build/step-01-clarify-and-route.md': {'overlay_sha256': '076f2f6d5b286d4aa1cc00d3fc3c0991ad23761c2da12b5af7fb44c1bad25ad8',
                                                                                                                     'upstream_sha256': 'e6afa01687e5586120dac79a4254215be9dbf60139c4c0ea4e3775d993c71e8d'},
                                                          '.agents/skills/bmad-code-review/SKILL.md': {'overlay_sha256': '23bd02f03743ad81da5326fece346b371580abf8114e9c5f377d226b8ffde1bd',
                                                                                                       'upstream_sha256': 'a52f75fa13d94ac99b1cd419c0ffba31697c778031439820a5ac9f801e8dc88a'},
                                                          '.agents/skills/bmad-code-review/step-01-gather-context.md': {'overlay_sha256': '9af810073f7a969eeda593dabf353986805636d5340acb5844331fd315ad3eaa',
                                                                                                                        'upstream_sha256': 'c01635ecfa08bedefa91d61cca274f19cb186a858beb88bc8d73e0a06cd9106d'},
                                                          '.agents/skills/bmad-customize/SKILL.md': {'overlay_sha256': '240d536d5f84f9be628ebb36b7b3e23ae03603d9da0d5cbc3c4658509fac6c43',
                                                                                                     'upstream_sha256': 'ef0d8a0361ecc8ebdac371fa54a05304302da0b0d9719d49217a2033f74fc979'},
                                                          '.agents/skills/bmad-customize/help/customization.md': {'overlay_sha256': '150970a6195a76e5e7c262991df5525676d6000922632857502cb42200110c86',
                                                                                                                  'upstream_sha256': '201b8ad3198ddc601bf015f91091a401a7aaab9146255db6675df67dcefe7d2c'},
                                                          '.agents/skills/bmad-customize/references/central-and-rules.md': {'overlay_sha256': 'a6732ea16f64ebca511475e687974c7d5f07fbce5de48483d7b139ce54d5702f',
                                                                                                                            'upstream_sha256': 'fa2243466f706706f5b88e61e525b35b80126688d03cfd157f56d42581ee750a'},
                                                          '.agents/skills/bmad-customize/references/document-templates.md': {'overlay_sha256': 'cb93631b5d1172be9e30f3af982649f309f1b32a5686702329a09d983665ba66',
                                                                                                                             'upstream_sha256': '4d2ff3051549b8717681021ef61df93f7db5d4bf0890bb60b49f9594b5faaff3'},
                                                          '.agents/skills/bmad-deep-recon/SKILL.md': {'overlay_sha256': 'd617c7f2d85b0cb0d5bb41deba5f2e894459ec2718f4cf009c842962be1ee2bb',
                                                                                                      'upstream_sha256': 'c9907ca4fbe08806610968fa89c2d4f50236ef67e9936523b4c49d8b71b380f7'},
                                                          '.agents/skills/bmad-deep-recon/references/codebase.md': {'overlay_sha256': '9d3f07da083eec5b54a4356c9974007dbfef68b1552b8dcd28e2bb7f70a5db83',
                                                                                                                    'upstream_sha256': 'a2bb082acca2414ed8dd07d922d80045e455a217a340e02cb2bb69c04b863820'},
                                                          '.agents/skills/bmad-deep-recon/references/draft.md': {'overlay_sha256': 'fef2f65ae96cfa0fbb735dc663adebf2f1193a8080059c47c75d00d6888fb2bd',
                                                                                                                 'upstream_sha256': '83f6d15529d047ed87a47f550042c863422402eeff6ac9f428d0c0aa35f16b27'},
                                                          '.agents/skills/bmad-deep-recon/references/finalize.md': {'overlay_sha256': 'd29584a8efe4031bba6a5db4494f9682f07c0712d1101d796f2213d180a70ad0',
                                                                                                                    'upstream_sha256': 'c5958d52db6d7d5793a53f5dac5fe18e3489fdae0dad73538d94240a0d43a96a'},
                                                          '.agents/skills/bmad-deep-recon/references/html-briefing.md': {'overlay_sha256': '3b2aed1f29d725d40f65c0231faafc70ba576e17acb10df0ccfd95952a63af65',
                                                                                                                         'upstream_sha256': '03975c16a13d99ce7fa10fc314605d54ebc8a4ad4a84777768e197100eafbd74'},
                                                          '.agents/skills/bmad-deep-recon/references/lifecycle.md': {'overlay_sha256': 'd3ddfdc1d4a0270e5a85d85c7b0466fd19ef72c4867169b0415a5e70357c4065',
                                                                                                                     'upstream_sha256': 'c4bc5dae475a7aaa3e32d1003c44cb9cce9a7d05b86074e28dcb944d9d87fcf0'},
                                                          '.agents/skills/bmad-deep-recon/references/process.md': {'overlay_sha256': '43775d2a11f7380bbae401b9853d84144aaf2bfc7f437835fe38f9081a1f0ae2',
                                                                                                                   'upstream_sha256': 'da4b4634cd1bde8a9a9e20bee895cee2bdb7b01d3e67f09be81af2f074b71bc9'},
                                                          '.agents/skills/bmad-deep-recon/references/run.md': {'overlay_sha256': '88d5c807a37d979cd469e668f8407f1db061443a1e3c31a8f93d3385bb1cfe44',
                                                                                                               'upstream_sha256': '764d4844aabd6116733c1d00ae1ebf1a9ead892110a44b815ff200aa45b20df2'},
                                                          '.agents/skills/bmad-deep-recon/references/synthesis.md': {'overlay_sha256': '5ff19f5b5e8555b736c62fae9ab71b8735480bfab9fdd2ff1bac21f0170cd5e4',
                                                                                                                     'upstream_sha256': '78208a591e6774f05fd87f6a4c990e3c34f819103a052a08331917df8108fda1'},
                                                          '.agents/skills/bmad-facilitate/SKILL.md': {'overlay_sha256': 'e3ac6fadf1ce49a965b5dd2974557c0b5d389f25e8420748448e54df7ecde6f1',
                                                                                                      'upstream_sha256': 'b21a7576b55bbdaac84d0fe84ae7791aecd1016d947d782ca08f3053e097913d'},
                                                          '.agents/skills/bmad-facilitate/assets/template-document-template.md': {'overlay_sha256': '4a895a5679fbfd69240c048ee3be0751a3cfeca6c75774c16ac689ce22de271b',
                                                                                                                                  'upstream_sha256': '503eda95cf3758c842690fbdeb1c63457cc7290c519fa63bd697bd2bfba27607'},
                                                          '.agents/skills/bmad-facilitate/help/facilitate.md': {'overlay_sha256': 'b5b588d180613cc986144665081c701cd91d428361f41994d3b75825c5013ac9',
                                                                                                                'upstream_sha256': '84bd4ffd42bb11ad60aabc62a8a08c21320da0f445d11f46858eaf8761e490cc'},
                                                          '.agents/skills/bmad-forge-idea/SKILL.md': {'overlay_sha256': '707d0a1853dcaa0469f759c118a60e36bf9b6f2c265e7a37409cc28608f9ae5b',
                                                                                                      'upstream_sha256': '2f528be1a4daa8eac119f51ad72baa0d938c1bb67d11933e574486505f56362f'},
                                                          '.agents/skills/bmad-ingest/SKILL.md': {'overlay_sha256': '38252e83a56b81210c203a42e6aceeddc5cf4776e08034dd3c8e4390a9168f7c',
                                                                                                  'upstream_sha256': 'c9c1c25318622be84909821f42bd5562ba706ef8aedc97da0936726427cc8142'},
                                                          '.agents/skills/bmad-party-mode/SKILL.md': {'overlay_sha256': 'b3744ad9a3aece716f8a15e186b65d516077aa8c74f77e3af3701e11cc3dc9cc',
                                                                                                      'upstream_sha256': 'db930073bedd4abf07477fe186854c091bbf367668feff89f031bac120d704ea'},
                                                          '.agents/skills/bmad-party-mode/references/create-party.md': {'overlay_sha256': '8f4ae6f618bc885b8ef0c27e3b3e5e92001ea3a9742b1ce4f71f807ad2abe16d',
                                                                                                                        'upstream_sha256': '296242239cf5a2ce7f98fc4645121f50dc0049cdf36bcd96061adbf19f3ee22a'},
                                                          '.agents/skills/bmad-party-mode/references/party-memory.md': {'overlay_sha256': '02063394bfb3f1d8a7a43e77262d109b87eaa86530e6487e87db11f6871d0869',
                                                                                                                        'upstream_sha256': '41d2d5068a025bb9ffbe42ea698e9baa8ccfdf2cd9679c951dbeaf6bab91b2ba'},
                                                          '.agents/skills/bmad-project-context/SKILL.md': {'overlay_sha256': 'a1d426ccfdc6a589d511f16ebb95bcd0e85172cae86a8d6137cf0cd53dd18960',
                                                                                                           'upstream_sha256': '0c6a3a4d0ef9498bb7298cfc45939321e8666aaaa3cbf848615f4612c55f2d9e'},
                                                          '.agents/skills/bmad-qa-generate-e2e-tests/SKILL.md': {'overlay_sha256': '7ffa87548242079270acf0ccdd978aafd2930e70bf7e23ede3720a4ed1334109',
                                                                                                                 'upstream_sha256': '9f7dda0cead99ec5da496e858a951fc883ce46b6f331e3c5c046e3e7cbd0c0cd'},
                                                          '.agents/skills/bmad-qa-generate-e2e-tests/workflow.md': {'overlay_sha256': 'f8e4306f9a8ee19a97ef5d501b970de334f87422f7046fc417cd633640200a8d',
                                                                                                                    'upstream_sha256': 'fd8183a7ffc832ca061edda1f48938146286432f781113f553a00083079542a6'},
                                                          '.agents/skills/bmad-retrospective/SKILL.md': {'overlay_sha256': '5ad3e706d1f243302cd809e78b9f440cea3e4e158b7fdf4a5af79ce1cc703ec2',
                                                                                                         'upstream_sha256': '5fdd8abc1d9d08ef7966a7ec54fa22eebe035ade4385eeb5ba06d914376d5d68'},
                                                          '.agents/skills/bmad-retrospective/references/evidence-gathering.md': {'overlay_sha256': '76747ffe5cc3408da055cb87a2006de14b6bb3c619c713176c4a5b6cac5c6882',
                                                                                                                                 'upstream_sha256': '1ca6a332049da4b83387f9b716baf45928d091d9c6649f6622a63de66f13affb'},
                                                          '.agents/skills/bmad-retrospective/workflow.md': {'overlay_sha256': '397d0eb97c80599b380dae8e2e4d4253310b8eab8a3179ae4802764b2d3a0f77',
                                                                                                            'upstream_sha256': 'b61d950b4f28987f5eaa8d79001ddec6b7ea025341d26054a2e10120db8b1350'},
                                                          '.agents/skills/bmad-review/SKILL.md': {'overlay_sha256': '86db5554acf07ac4006de4f2b20bf0d563e9327b6494484ecdff7bfb974e74cd',
                                                                                                  'upstream_sha256': '6da5ec20031502bd390fe071b9cdf8aa728c7c8e82731fb7c0dc9b7e69eb3cbf'},
                                                          '.agents/skills/bmad-shard-pro/SKILL.md': {'overlay_sha256': 'cfe98707092b4040c969002e8857d77d8c7146098f9840c07c6b0214af9af86d',
                                                                                                     'upstream_sha256': '900eb03018a2b0266a489942f0681a54c106ec00f5d0dac9353e55d462a1d5ea'},
                                                          '.agents/skills/bmad-shard-pro/help/shard-pro.md': {'overlay_sha256': '12e7cb873bd5bd79dd4129e69406f71f4494278283594cd7a1a6014e7735cd30',
                                                                                                              'upstream_sha256': 'cc9293a8a0436eb014902a7ae3b5dc04ba55fd58dc871c70d75a2f41983ce35d'},
                                                          '.agents/skills/bmad-shard-pro/references/update.md': {'overlay_sha256': '39a2b705569f4d79b93d599be84080e26cc4d57dc22f732b758631329e07422c',
                                                                                                                 'upstream_sha256': '0e96812e3f51488bc83eee26cc30783a44c2a2abdde411cc5b9ccefa93d760a6'},
                                                          '.agents/skills/bmad-walkthrough/SKILL.md': {'overlay_sha256': '15a002f975441bbd57ce6f6dd458729955ebb9c2bd603b74954919690557e1e2',
                                                                                                       'upstream_sha256': '31c915af7d63faea30124d550cefc0f0e0cfb5a45bbd414cccf7f96bc20f7c47'},
                                                          '.agents/skills/bmad/SKILL.md': {'overlay_sha256': '87e6fc3434193aa91c9a245ba8f41fded10bd540b3c7bf169478211effb69165',
                                                                                           'upstream_sha256': '5bd2e85072c7ba7d841587a89e4f37a9a59e3aec97e64f9f9f1730795cf4adc3'},
                                                          '.agents/skills/bmad/references/help.md': {'overlay_sha256': '54c4e5c153d09dcbc69aabeafce10bf6fa9025ef5b88372934180c3de7fe329f',
                                                                                                     'upstream_sha256': '7d506536ca1e19e883edfdc74c6896f9e25714e7953130af137c697f03d1e384'},
                                                          '.agents/skills/bmad/references/initiative.md': {'overlay_sha256': '214b71394a689a0519c26c1ad10086ec34df1f3a22e8e960ff82d72df77ae7ab',
                                                                                                           'upstream_sha256': '30afeaec32b521ea8d71b565dea21531f2ae4e91ce257228a29099f063014dfa'},
                                                          '.agents/skills/bmad/references/migrate.md': {'overlay_sha256': '423e90111d159e8b4416c615eaeb1f50ca158a9d54a20d06758f335eb639013e',
                                                                                                        'upstream_sha256': '47977d1af052fffa4270c1bec59f44637ccffe99fdddf5e4efb0ffcfc00ce090'},
                                                          '.agents/skills/bmad/references/setup.md': {'overlay_sha256': 'f06566105352cb886232bee48096a6f511f72c9d6620d151f7c22c1bb92609e0',
                                                                                                      'upstream_sha256': 'dcd4899d51ea73a6a8f6a74c18de9767200c7b5a1831c2b06409b1b7954ee290'},
                                                          '.agents/skills/bmad/references/tutorial.md': {'overlay_sha256': 'e963b5ed2b982bbb5ecc0d9261cce9200c46e9b1a2f72195717586e7db9649f3',
                                                                                                         'upstream_sha256': 'b4f4133d9ff9eb3273844b1ef78aec3122e48e72b81e8f1b70682ac20cb1e52d'},
                                                          '.agents/skills/bmod-method/doc-templates/template-arch-epic.md': {'overlay_sha256': 'e91b1075021c15fe4f52940c0cc16d5e65124c8b3606a7e8323c574b8981ae97',
                                                                                                                             'upstream_sha256': '1580c916f3dcf1c18702787d71eb19105ed3aa1941dca6461a6e61862705e72f'},
                                                          '.agents/skills/bmod-method/doc-templates/template-decision-record.md': {'overlay_sha256': 'c574d37e00fc040d19ab49ec4d05f302ef6a789d1e531ecc2daa2119aece1f79',
                                                                                                                                   'upstream_sha256': '274abf4209ed5d533f7c0ad1a32b8f61921bf6de300dd0d227b55a2df5b26961'},
                                                          '.agents/skills/bmod-method/doc-templates/template-prd-epic.md': {'overlay_sha256': '11b3fbb13f62c63141b053fb573243f815ae4e5ba819e7fdc60a3fbea0113063',
                                                                                                                            'upstream_sha256': '8f54e2f63061ddf5104d3c4ccae4a52549915327285f9a5254f6f68a7c40e40d'},
                                                          '.agents/skills/bmod-method/doc-templates/template-prd-program.md': {'overlay_sha256': '086d64f255004326cc2ff2245771d098adacdbab5519c23b87048a691bb01ca2',
                                                                                                                               'upstream_sha256': 'a15e23ed4bfb74a62c8ed6bce55cc4aeabdeb468943dee3a367d215579c66e9c'},
                                                          '.agents/skills/bmod-method/doc-templates/template-prd.md': {'overlay_sha256': '7646ca1c8d03d4270770a4884b0a22860287b4863e7e1d9479c28229ee9aee54',
                                                                                                                       'upstream_sha256': '3332a73aa1fe6d98eb877f8e1cbde07926bc0a22612d252b3312128c1f650871'},
                                                          '.agents/skills/bmod-method/doc-templates/template-srs.md': {'overlay_sha256': 'c07749564c5a21bc795ef6d344c88e60babc22bf9abbbd7baf12000ddd06bc89',
                                                                                                                       'upstream_sha256': 'fde32797c6d63318dd7e8407cbf487b734c9d87bbf63ecee031fba9d130b0386'},
                                                          '.agents/skills/bmod-method/doc-templates/template-ux-epic.md': {'overlay_sha256': '15c65a6879f5c224989dc9e1961ff3ab984efd0b4dec9d1c082bc44806f56d6a',
                                                                                                                           'upstream_sha256': '70d4ef96f3325603e0dc87cfeba271712c006faac66f105c1298be208ef2e656'},
                                                          '.agents/skills/bmod-method/help/routing.toml': {'overlay_sha256': 'fc32cd8f92002b79b6b99ae589032079b76798f136490a086947dfc930a48d08',
                                                                                                           'upstream_sha256': '6391aa01f35c239439b959f6c9bf800ddc1c063d24ece4a7a3316bb4f38bc5d4'}}}},
                'payloadSha256': '65a06bef98fd5449c86ef41bb6b60e163dfd3cbd4fbfb99b78c1ce35f7795ff3',
                'profileHashes': {'group-instructions.md': 'faa177679ae94d665748e71f5541223399f50718909ac37ed1f95a576db249e2',
                                  'legacy-cleanup.md': 'ab8ff42786a77c18dc0d530225f19d8c16a1f900f77b72b867595fcc1d75ac28',
                                  'profile.md': '7d8ce36e5c57191f266a3a35794e8360939472405e147bad5b837e9470f08722'},
                'skills': ['bmad',
                           'bmad-advanced-elicitation',
                           'bmad-agent-analyst',
                           'bmad-agent-architect',
                           'bmad-agent-dev',
                           'bmad-agent-pm',
                           'bmad-agent-po',
                           'bmad-agent-ux-designer',
                           'bmad-brainstorming',
                           'bmad-build',
                           'bmad-build-auto',
                           'bmad-code-review',
                           'bmad-customize',
                           'bmad-deep-recon',
                           'bmad-facilitate',
                           'bmad-forge-idea',
                           'bmad-ingest',
                           'bmad-party-mode',
                           'bmad-project-context',
                           'bmad-qa-generate-e2e-tests',
                           'bmad-retrospective',
                           'bmad-review',
                           'bmad-shard-pro',
                           'bmad-walkthrough',
                           'bmod-core-tools',
                           'bmod-method',
                           'codebase-wiki',
                           'merge-reviewer',
                           'output-style',
                           'release-reviewer',
                           'security-reviewer',
                           'wk-build',
                           'wk-goal',
                           'wk-plan',
                           'wk-project',
                           'wk-verify'],
                'variants': {'external': {'agentBlockSha256': '043dc72eb74788d3f64049c8ae6272f522a1da024850fef992a2b065abd24265',
                                          'capabilities': ['adr',
                                                           'archaeology',
                                                           'audit',
                                                           'functional-exploration',
                                                           'ingest',
                                                           'lint',
                                                           'merge-repo',
                                                           'query',
                                                           'release-review',
                                                           'security-review',
                                                           'synthesis',
                                                           'visualize'],
                                          'files': {'.agents/gitlab-workspace-kit/group-instructions.md': 'faa177679ae94d665748e71f5541223399f50718909ac37ed1f95a576db249e2',
                                                    '.agents/gitlab-workspace-kit/legacy-cleanup.md': 'ab8ff42786a77c18dc0d530225f19d8c16a1f900f77b72b867595fcc1d75ac28',
                                                    '.agents/gitlab-workspace-kit/profile.md': '7d8ce36e5c57191f266a3a35794e8360939472405e147bad5b837e9470f08722',
                                                    '.agents/gitlab-workspace-kit/references/bmad-entrypoints.json': 'da97342a19cd2cbd01b02dc6c653d6d8c8441fb1534835c08e6cb123d4863d0c',
                                                    '.agents/gitlab-workspace-kit/references/bmad-execution.md': 'ea07f47bcefc8fbf20b0076c4c6dc627281fd7501a64184cb26c25a23cf4aabe',
                                                    '.agents/gitlab-workspace-kit/references/review-launch.md': '1d41e6e4678a3fc10598d35c65e45f8cb7891716b03b4c1cc22cdf2a154823c3',
                                                    '.agents/gitlab-workspace-kit/references/reviewer-execution.md': '1dffbd31a1f4fb75eb90cf81ba0b846960e1ec5bed0224a7d1761002e3e95593',
                                                    '.agents/gitlab-workspace-kit/references/workflow-group.md': '7581d754a8e6735716c48ec13ab61c4068ce81d56ee9b3a7d508457d2093aab0',
                                                    '.agents/gitlab-workspace-kit/references/workflow-repository.md': '2a73d1487c3efbb78487d5874465361eabfe592dfb81430a45f9d00d24b15d80',
                                                    '.agents/gitlab-workspace-kit/review_launch.py': '7fa04df2a94c0ba474e3a3c270b190188dd383687b92480c25479dc4e674b51b',
                                                    '.agents/gitlab-workspace-kit/run.py': '90e479f198f331cb007c96701656e188dc9f8a25a1bfaea73f5fc7bc4ba154c7',
                                                    '.agents/gitlab-workspace-kit/runner-capabilities.json': 'ac948e93316136a9d0cca4ed1212d76d166278ed5816234977cebf05da7da27d',
                                                    '.agents/skills/codebase-wiki/SKILL.md': 'e3e08f4b5b4ca444869a271f105269fd588a2fa073356946bb569bb38b599cbc',
                                                    '.agents/skills/codebase-wiki/VERSION': '179a5390966e85c2071a87c1b31de13df67460665196f6529f8c4986842f81e5',
                                                    '.agents/skills/codebase-wiki/agents/openai.yaml': '9271764c5926e0b6bdbdb6dc3c85b993239457af0fd8afb1bf5d4eb5ff69f16f',
                                                    '.agents/skills/codebase-wiki/assets/adr-template.md': '997ef0b94714ec9f4f55eb76c5b8f90f1b8a662e12f6e0d003c1ed8bf7abac76',
                                                    '.agents/skills/codebase-wiki/assets/architecture-template.md': '08989136ce9397b67a20e42da1dbc19087e5e0af56f1d6fae2d40f691e00de6f',
                                                    '.agents/skills/codebase-wiki/assets/business-process-template.md': '53ab7f3ffdbf2be82ca91e40b002368d2540831cd0220e600dd79b50bb98fac3',
                                                    '.agents/skills/codebase-wiki/assets/business-requirement-template.md': '836f1ebef48394332042215fb93936011df339d577b5bdf2c9313402aef4fbb5',
                                                    '.agents/skills/codebase-wiki/assets/business-rule-template.md': 'd96d6350067d39325e5157713fad7cb01cb679e1b59686138bc695ca4cd73351',
                                                    '.agents/skills/codebase-wiki/assets/code-audit-template.md': '30fdb37c64cf1993315ef970e73ae722ef6cb8ec4981a2c4f5449f22ad062340',
                                                    '.agents/skills/codebase-wiki/assets/dependency-template.md': 'a8a0938561f73b2d4c219078f19f3e073892f8ba037b5ac8ac54877e465fef6c',
                                                    '.agents/skills/codebase-wiki/assets/entity-template.md': '3b5fb91091cfabae861f7eb392a7fafd1c99881f0f81041641b4ec026e0d8a81',
                                                    '.agents/skills/codebase-wiki/assets/index-template.md': '9e3cda87423d6b864a1c6a3fc17d6c62c3496df83f3cb559af350cdbed1a2ab7',
                                                    '.agents/skills/codebase-wiki/assets/log-template.md': 'c972b51bd8960efbae76fd22b803c341f18ad5589eef336d828d1d37d531472e',
                                                    '.agents/skills/codebase-wiki/assets/module-template.md': '143f3ddc4940701781bbfe50a33038937e538691924acc824cec02e1b98ec435',
                                                    '.agents/skills/codebase-wiki/assets/overview-template.md': '82326001b3909f49eecfb477c65f9b33535c5bdc2c7958014f03a8a152481ccb',
                                                    '.agents/skills/codebase-wiki/assets/pattern-template.md': 'd67e94285fc7f12b2840194762358f8b105e9a1c3319a5624bcfbb619cfc9594',
                                                    '.agents/skills/codebase-wiki/assets/project-function-catalog-template.md': '8d7814175101eda405d599de0a53f7b2edc7f27f839c7d6853dfc9d955604d35',
                                                    '.agents/skills/codebase-wiki/assets/synthesis-template.md': '45bb257325b139ffe54f2094f13cd364dd5ee96a535434462b5a8d0b199aebbf',
                                                    '.agents/skills/codebase-wiki/assets/target-agents-block.md': 'fffd323ff097f56cff42569c3a583abc5834ac61e619c68116acdcf39402168f',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/architecture/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/decisions/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/dependencies/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/entities/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/guides/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/index.md': '86343caab1719ffae12c8e5d90ad49dbab4b9061aabce8c3b419d9346e46eef1',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/log.md': '8f4d65c7c434ca6882fbe0a499cf16447b45adf7e343d8e0a91ccef964a9e4d4',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/modules/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/overview.md': '75bb18d2cd3c907f52ce3659ddd8c453dceb3308d99641e178facef42faa146b',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/patterns/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/processes/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/requirements/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/rules/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                                    '.agents/skills/codebase-wiki/assets/wiki-starter/synthesis/.gitkeep': '01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b',
                                                    '.agents/skills/codebase-wiki/bin/tgrep-manifest.json': '7e33ba32fd52af6c6ea03f3023d4487d79a7d2823c7e63e3232ca3c0737b6f69',
                                                    '.agents/skills/codebase-wiki/bin/windows-x64/LICENSE.txt': '968a3f0abba37c91bc9d62164072c706d07db794e38b804cf1fa519d90d3547c',
                                                    '.agents/skills/codebase-wiki/bin/windows-x64/tgrep.exe': '9b90e4446e2cbf05e1da086547501e35d7b32f0f6d5f687548cf270b07fbd9d7',
                                                    '.agents/skills/codebase-wiki/capabilities.json': 'fc61c7accb20fe6e0354933d04b636642078c9a7b00c9abd2c5fb1fd90986a3a',
                                                    '.agents/skills/codebase-wiki/references/adr-workflow.md': '24c21d699fc1463c9a285fa5db1fa159a7d89b2b9f3277b52433ffb948a9644d',
                                                    '.agents/skills/codebase-wiki/references/code-archaeology-workflow.md': 'c511f7c9fe41bcbfb20255c5089f5808f1e524e9e5d0d52a0a5e2caca89e7b22',
                                                    '.agents/skills/codebase-wiki/references/code-audit-workflow.md': '9bef581dd0bc308290d74e1a6d711f60c6a3fdbbc45fce7aa6824e7755f35c83',
                                                    '.agents/skills/codebase-wiki/references/follow-up-actions.md': '5a2ba02d617b9564cdd3b086188984f0a28bfbcf05684108597eafa3afa70c82',
                                                    '.agents/skills/codebase-wiki/references/framework-maintenance.md': 'bbe3f935e423e8cb1dc709f1c5545683964e4788719237b8fe0238985931799d',
                                                    '.agents/skills/codebase-wiki/references/frontmatter-spec.md': 'e7cc98ac570ac970ad81a5df73ec418c9d24f7997061fd87b0bd1c54c04d568e',
                                                    '.agents/skills/codebase-wiki/references/functional-exploration-workflow.md': '92c329bcda0c4b33be6d91a189af7960d100892fd033637248f49ddf78ddb93a',
                                                    '.agents/skills/codebase-wiki/references/hooks-specification.md': '00831172e2d8ec47cdc7290bcebc7ff8dd2fbf2ee6adb82e8e0d5c9bd8d1e9f4',
                                                    '.agents/skills/codebase-wiki/references/ingest-workflow.md': '36c6510d8d44bc0616f4c42ddbfef115077109bf8587fb44814a12bdbd38221b',
                                                    '.agents/skills/codebase-wiki/references/install-workflow.md': '9055f2635b05cf634f2b57bc2aabbd8a00db77f01ce159af7cb32019f9179a1f',
                                                    '.agents/skills/codebase-wiki/references/intent-routing.md': '5397e36f7a3ac894834ed1b41bf9ee3f12191e952aa8753c3039e779b1d690ab',
                                                    '.agents/skills/codebase-wiki/references/lint-checklist.md': 'df4ad401ca80defdd942e77be7a46775c299538cdfb5f38f164c6387cf19a7b1',
                                                    '.agents/skills/codebase-wiki/references/log-operations.md': 'cb6515a4f541a687d59a5be5bc2cc74c256680cfc5d1cef4a0c151402589e1d1',
                                                    '.agents/skills/codebase-wiki/references/page-types.md': '0f1291deec1baa754ea515d2658e63755535698bf3612f0e56b07b46379818f8',
                                                    '.agents/skills/codebase-wiki/references/query-workflow.md': '398ac7d90864a4af6a0fdc2a1f1dae848f09f56bda38325cbacd1e20dba0d9f3',
                                                    '.agents/skills/codebase-wiki/references/resource-safety.md': '08c30065346a7e5f1bc3152a791b046295cf5c93a69ff6c2e8a5b8e3a7906e05',
                                                    '.agents/skills/codebase-wiki/references/source-discovery-workflow.md': '59f206a3bdb5a4a7aa5f7ea0d05c7e5209d90c6f2857dbac634d10ff1ae55126',
                                                    '.agents/skills/codebase-wiki/references/synthesis-workflow.md': '9c90da619f8fc1f269b6a89b7bc62d2a7a4cda6043614b327a95efefd65507cc',
                                                    '.agents/skills/codebase-wiki/references/visualization-workflow.md': '953c733ef3853557fb8060457811cd789df73ecdb199234995f52f35851459e9',
                                                    '.agents/skills/codebase-wiki/scripts/adapter_checks.py': 'a6addad72aecc8edb2af7710e9a2f2d1fb98df076594934cacd16efb955d72e6',
                                                    '.agents/skills/codebase-wiki/scripts/bounded_process.py': '9fda0fb823a51b237a21280a05b32c915a8c182bf9c875af7d64d94429ec2355',
                                                    '.agents/skills/codebase-wiki/scripts/check-dual-entry-sync.py': 'a2a57b8207e434da32af330f839e6643896ca4481887f1ad1cd7259a39def799',
                                                    '.agents/skills/codebase-wiki/scripts/check-stale.py': '8d7fca9adfbe022804d4d65ace275f3560de2ede0eeb119dbda30e345e84ed94',
                                                    '.agents/skills/codebase-wiki/scripts/doctor.py': '6dabfe61c62b32b506b2053d1b259d2de8d0999b6baebdd003fa0473d79e13cb',
                                                    '.agents/skills/codebase-wiki/scripts/explore-functions.py': 'e176afc053ced17ff6323b2cf3b2d68bd92375dfba87dc3bfa515ffb3372e644',
                                                    '.agents/skills/codebase-wiki/scripts/frontmatter.py': 'a33b588e1f06e1d69ac77ae7e51061e5df1c441d658d9c4a5a86f9f4a54b4368',
                                                    '.agents/skills/codebase-wiki/scripts/functional_inventory.py': 'b89a0085b422469f4a96e0fe1f690992b2e38cdd332d86fc597da3d7dfa6d3f5',
                                                    '.agents/skills/codebase-wiki/scripts/hooks/common.py': '5bbbd3a7e3ba44fe62eefec748cefeaed6758c1e68d4f2d3e6d56f9d9708b5be',
                                                    '.agents/skills/codebase-wiki/scripts/hooks/wiki-log-reminder.py': '0584845d838a85f3664ed11383b359a9c7ba5c70b7c5d7c56f26f13d18b86813',
                                                    '.agents/skills/codebase-wiki/scripts/hooks/wiki-session-init.py': 'a79658b36272347132c7e91ddb2669e67e89b3b53af1679e9766dfe237a9a782',
                                                    '.agents/skills/codebase-wiki/scripts/hooks/wiki-write-guard.py': 'a1fdde87fd5cb6c301f33694c552fde2ee4868de1c896be8a17a004657e93e74',
                                                    '.agents/skills/codebase-wiki/scripts/ingest-coverage.py': '3b3e29d693fb76503a42362dbc1106bd1598da47ed0ec8ca6c334ad5738182d1',
                                                    '.agents/skills/codebase-wiki/scripts/ingest_coverage.py': '6e8f8d22ef2ff6e9c52b911c4b5cfafd56ac1b0250c053235ce788683d453d3a',
                                                    '.agents/skills/codebase-wiki/scripts/install-framework.py': '746b2bf43d4f7dee731767e28632c60089b516959f14d2fa91a0c4240009693b',
                                                    '.agents/skills/codebase-wiki/scripts/install_state.py': '872543220828bd7b45dc710f0a73366294a7329c8c2f01b3a6780f4c7c091cfa',
                                                    '.agents/skills/codebase-wiki/scripts/lint-wiki.py': '8c4418f286fa0efc6baa96a9bf602eed717b8809bf2864318e6e55e476139929',
                                                    '.agents/skills/codebase-wiki/scripts/offline-git.py': 'f43a6328e1b218b8d091088708b65977f248ff52cbbf5b2b583c083407ce5157',
                                                    '.agents/skills/codebase-wiki/scripts/offline_git.py': 'bddfeeed1d9456d8a262869fd85072c6cc7c0aa13f7c07637e01b4db1bbe0a60',
                                                    '.agents/skills/codebase-wiki/scripts/parity-check.py': '3332564ae8bd1b24babaaf0c1283282870a23b95da01e93ad2a0226e6c7507f4',
                                                    '.agents/skills/codebase-wiki/scripts/project_scanner.py': 'cf003cf6b4b9740d7642e5b200a4829e2a3918c17c2cac66ba9f059486fa3724',
                                                    '.agents/skills/codebase-wiki/scripts/rebuild-index.py': 'b62053d626c747e6a78cca11ed47de28fec683671bb16a14240b05286733eb58',
                                                    '.agents/skills/codebase-wiki/scripts/scan-project.py': 'c4cbdcc36acbf8dbadfeca4537e60935a66eff1d552320612707dbde3eb1f46b',
                                                    '.agents/skills/codebase-wiki/scripts/tgrep-search.py': '53b2e09b18cda940301dcdbd82b68f127939113861ef76a58903af7e75e10dd4',
                                                    '.agents/skills/codebase-wiki/scripts/transaction_io.py': 'a2af7b97733c34616d825de37d3fb9fd670cfea02ddc86d1af95e62102f33e06',
                                                    '.agents/skills/codebase-wiki/scripts/validate-code-audit.py': 'eb9e1835ef6dc73aea71b95909d2e1f77fd7af7d5d36fbd34a6baa099ade53ff',
                                                    '.agents/skills/codebase-wiki/scripts/validate-frontmatter.py': '724652d19832bdc481c0a50bf55348907f5a1f4038ce8f077d5d5d24e99a893a',
                                                    '.agents/skills/codebase-wiki/scripts/validate-log.py': '8c3b8b6dcc54f2a3ce73ca977738b6bcedaa25fb3a50accd3295d02487a36f57',
                                                    '.agents/skills/codebase-wiki/scripts/wiki-stats.py': '73e7774695cff737dd28ab8733673b97f39f70d5a54363179086c70255922674',
                                                    '.agents/skills/codebase-wiki/scripts/wiki-visualize.py': 'a22e56513d2283988e37eb41be3c6adeb4c6b9dbf04f3147ab95c0389e51153c',
                                                    '.agents/skills/codebase-wiki/scripts/wiki-write.py': 'e2375b8085f6138b0aaec378732a9dd5635bb16261d833d593e8d93fc8ef3186',
                                                    '.agents/skills/codebase-wiki/scripts/wiki_links.py': '8f36eb8c15b7830216f6f4ccd758e5102489589c7fd170f171073026b35eeb64',
                                                    '.agents/skills/codebase-wiki/scripts/wiki_transaction.py': '45970a35b3649c872aa389783526eefbebe82a241dbc3a3a4552969a29ac5195',
                                                    '.agents/skills/codebase-wiki/vendor/archify-manifest.json': '980418e6284e6e434fd7b9c69105c394d7710f4f06f204f74df843d299358b38',
                                                    '.agents/skills/codebase-wiki/vendor/archify/LICENSE': 'b799ab081703e7821ae5096d2c1abdf14bbdc75e8ea1c4045998c36ed6db9706',
                                                    '.agents/skills/codebase-wiki/vendor/archify/SKILL.md': '93434ad579983f4cff639c2b7230c311e0785cc48a25b66b1498e1802be7de91',
                                                    '.agents/skills/codebase-wiki/vendor/archify/THIRD_PARTY_NOTICES.md': 'ae6f236bd0aef72bad196099aa8687cccff6e01cc3a60e6c32bbad688266f678',
                                                    '.agents/skills/codebase-wiki/vendor/archify/assets/JetBrainsMono-OFL.txt': 'c1ab7c666206842a02b35b30770dac0d7a10156ed401c9defc3f02a754d89e90',
                                                    '.agents/skills/codebase-wiki/vendor/archify/assets/template.html': '4fe243de7448f83d2123e987db5ec2539b662480a6e3ce3c90deb9e0c9ad11ef',
                                                    '.agents/skills/codebase-wiki/vendor/archify/bin/archify.mjs': '175906c2287e86667ea7b23c829d2beecf8d62c920cabdc81579ee1cd8395206',
                                                    '.agents/skills/codebase-wiki/vendor/archify/bin/delivery-update.mjs': '24d92f908d91ece10ddcefe979f7950f9250023813c41777022ae5d948aa8e2c',
                                                    '.agents/skills/codebase-wiki/vendor/archify/bin/finalize.mjs': '8eb3fbe4724962e1bd02a9e47a54315c87697167f99500fad49cd8ac65886f64',
                                                    '.agents/skills/codebase-wiki/vendor/archify/bin/open-artifact.mjs': 'b0ab5f37c4f4556f76040dc862744afe9d4b65f319f35e1f9b505e0344b9c409',
                                                    '.agents/skills/codebase-wiki/vendor/archify/bin/preview.mjs': '95bdc09c7ea2679f137bf1bf4248cdb401a54da979ff4a16d518caafeae0070d',
                                                    '.agents/skills/codebase-wiki/vendor/archify/bin/recover-output.mjs': 'b3f7db21b3fc5341326207c1259aa787730120f42179eff50e481b0c6ad1e2d4',
                                                    '.agents/skills/codebase-wiki/vendor/archify/bin/visual-check.mjs': '394ef7f4a5aa64592395c12f3dcbf5013f3961a5074cd8ce00e5c2a05e208469',
                                                    '.agents/skills/codebase-wiki/vendor/archify/brand-marks/README.md': '8b771a16322ce9ea47fdc00b9935e33adf0f3af608f2d735235443e15ef622e2',
                                                    '.agents/skills/codebase-wiki/vendor/archify/brand-marks/catalog.json': 'e1a6c555cbf8ea36fb8100a4a25824e7ab87bebe9871e450ba05b6dea3b036d6',
                                                    '.agents/skills/codebase-wiki/vendor/archify/delta/architecture-delta.mjs': '80f25a93c1ae6f40ebd6c066a3cfbff468fc48f258755d3740f6347a45ebe7a8',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/agent-run.lifecycle.json': '5ba36f5ce91ed428cb48b599e275424916d82b619b9a3231cbd1bbc3966fc54b',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/agent-tool-call.workflow.json': 'd67965d50872c97e4ff3476271e645bf19fab6b3ab44e111bdb44b063e3aa36f',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/archify-dev-activity.timeline.json': 'e9c8d76528e8c38a68d9a8df2499c462f6b9633292ea43bf33350546ef2fd3a3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/archify-repository.tree.json': '970617ee844ecfb1bb792c677aa8b85688abfd2cf8ab2365dc03ea9e26e6b9c7',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/async-job-roundtrip.sequence.json': 'b8c6c52f1763ede2933c77deb8da59b3e06917bc41d27e66df896136456b859a',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/brand-aware-delivery.architecture.json': '211c126ebdc5f0124617b1067cecfb858143a1a18fd10621d01f5765c7de3b5d',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/cache-miss-request.sequence.json': 'f8486daa803fff6c295cecca4604c561fbbf9acb2e83326022b5a87639e8afe6',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-platform.base.architecture.json': '81d55a2e86fc39f6473b32dfba986a12d3b7a705a95821844865b1dc831c9fe7',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-platform.head.architecture.json': 'eb4ae056035dd3316414a5d7f6599525107b5d1af7bedbd905460ade77daf5c6',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/checkout-request.waterfall.json': '55a5f74699a0f0e44018a4a000556d43c90430b95f39accac6141af8318b5133',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/class-payment-processors-rendered.html': 'd94a3ea55770d1cd2685a7ad6bccf194acecf07b505f210ba56fd2d3307d52a5',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/class-payments-rendered.html': '40574bed3eb6ad5ecd1325f41597335676bed7242912f41ae2876af183e5a874',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/dataflow-product-analytics.html': '3ad4b3badbcd6440d1ca06ed87070e7e1ebe851840bcd8651cccd4536ac3f99e',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/delivery.explainer.json': '188cf8777816ac034dd5a92b04bf427b0f1a8dbfa0956ae072b2d4091427806c',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/deployment-release.lifecycle.json': 'e3dc105d03c1c9881160006cdace23cb5d8533803e337caf0ec287c64e775275',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/erd-orders-rendered.html': '3d0dcdda77c8436762c0b4e07c52457d5b16543cddc5e6aaf1f47d099b17a694',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/event-stream.dataflow.json': '3bdd77674282009c7c68d588cf8a3c495bc98a3be1b9c45327fd1801a6f83a23',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/example-rebuild.waterfall.json': '77d610013a5aab031df739c207b66ebc26e1740371b51da06956ecf06b5e9929',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/holiday-planning.workflow.json': 'b98354f921ca45842fed235db09fd4f19d94adc16865876f438c0d699d05e1ea',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/incident-response.workflow.json': '630be98449925d2716ecb8439f404b2bff5fe65ba905b0ad0baea6d96890c526',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/lifecycle-agent-run.html': 'c31f00939790af2b9f417d2dd440683382cd3f49c7d91d13953b5b1bebdf755b',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/locales/de.json': '77975293855578923fbbee29f478d9d84002c04d6a7b3e22cd9db8cf3fb414ba',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/locales/fr.json': 'ea1af868932eb22761094a4950b769fd0634430fe706fc4ea4335eca7f0529bb',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/locales/fr.partial.json': '8958a8354ffccce2ce63ac21b3f8a0f131086f532832445a3fe7feff02200397',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/locales/it.json': 'be8cd15fcd0311521dc8ae1f35bbcf8e33a180e20e5ce94fd0d65dec4e147e6b',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/locales/ja.json': 'bb6d66d7e1126c5c622423317a536728820d3fe686be90d0c9cc8f6ca4ff3e67',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/locales/pt.json': '8e3c6a054183e96465bd882bc23d38eafe19c0484eda5709f4e2b37e132e0731',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/locales/ru.json': 'ea673bf7156d87ac43d754839155a1a145aafa481b5de540e04d1f8d3ec008d3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/orders.erd.json': '1777a374647084466f4d7ce3a968004be6ab70ac9cf82459b96bed7c556cdfdd',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/payment-incident.timeline.json': 'c1f535b3cc915ddd47ecd7df4e3ef02c441c8c3191daced5cf4422cff8dec95f',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/payment-platform.tree.json': '1e99f37b3845d67fa97c9a2ff33109981c23bfdb0d03ba05b7d92944dcdfc61f',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/payment-processors.class.json': '98742b997db4782981460e8110e5fba899d8500c92c086aa867c5c62c3b89222',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/payments.class.json': 'afba837f97a041e14687cbe8893523232c4afad7afd922d9b128606d1b3f12c8',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/product-analytics.dataflow.json': '8a635db9e51a5b1a8d2955b9d66f5b9a450e0a298432ce8f2e2f0be11f372e05',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/production-deployment.architecture.json': '610a5614667e8f108bdcf1769c9d7af5c3ce0fb62be3ea50550b10eb752e4bda',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/release-delivery.workflow.json': 'dbd5c174af66296caec372e7214cf4df7158b50a563508e16826b95ab8d1cd6c',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/sequence-cache-miss-request.html': '1d5900665532daa696681210023e08b95d6858c96781b4bbb26c677c301bcd0d',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/subscription-billing-rendered.html': 'b4f11e17fda7ed78ef818367f71de4898bb43eafe0a7757f26f4e1277bf16ec3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/subscription-billing.erd.json': '89945699d92b9cc0ab91263cf38a07c350867d260eacd5d8ba1dc835fe2d22ed',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/timeline-archify-dev-activity-rendered.html': '692d8b48257e227a9ccc6a699bbbdf5a48c07cbcd08557bd8b48c1ecb3848aaf',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/timeline-payment-incident-rendered.html': '222c4995eac9e1ffcfabc1297174504f462149607ead1a281607eaaf9f73dcd8',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/tree-archify-repository-rendered.html': 'a000d17dd87414ada14f1e5039e95cb0504f7194529db336d72a2f2369d72a07',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/tree-payment-platform-rendered.html': '1f7b0a95699d6208fdaeda801cfa7e261b8ced13ac17be3de86dd5246987c250',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/waterfall-checkout-request-rendered.html': 'aaafa380d6eef4cebd8a7461ac1e7bbeb960b4d445139ce447b86af6caf6db96',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/waterfall-example-rebuild-rendered.html': '873b684dc631e1942979c5d02dfa4d789d24dc2a30a7b32abdd7df533c607006',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/web-app-rendered.html': '37b490991c6eaa483b36bd37b7886ed52fd5a10f2351131dbde8197807c07f73',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/web-app.architecture.json': '95e051b27a9e4a3307e194c0f666fca4af51470be7e2228d400ff48aea5b353b',
                                                    '.agents/skills/codebase-wiki/vendor/archify/examples/workflow-agent-tool-call-rendered.html': '38220f39f8110f9f0b1fdbd96fd750bd33a3750de45dc2913827e3fc30224c85',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/browser-check.mjs': 'cbbebfca2cb58cde0791f349e4f13490c0d085ce2f8653279139cf2aed334677',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/charts.mjs': 'bb49c5e8e5d6ba70a511d292dbac6a47953a010b67a8563e5f68222c7b220390',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/check.mjs': '151211edd6f1b842ee63b1aef8682cb68e6237ce3b9e7a81e09667420f2b9b3b',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/diagrams.mjs': 'bb4aae343968db5a5ad70c368ad41dcc9d2ac93f3ace02645059daf33cab16ba',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/diff.mjs': '0851a6b9715a3f277308cb88c84a5ef5fc943f09a9e0a391a573438fe8a30fbb',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/inline.mjs': 'e024b719a365077b547cb3d50ac9909db7e080ca5bde62387e5d62ead3f819f3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/layout.mjs': '656232369fe0394e35f827c1b5295fb8f14d315e7fa53d5f16248440519736c8',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/page-bundle.mjs': '1d4fc3f65b4eb4207a0c3b86a2968310f931a9b945fcd1fc3021ce98a29f7310',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/parse.mjs': 'dd0d05672e92453b1b1cea31372792cbe03aecdd80f21e2f3aa0eda49d3be853',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/patch.mjs': 'b2721021de474431537705d696325ea01eb946e9095e8476fad1802d2fb5be4d',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/prepare.mjs': 'd8ff050738d7c858d62641b069455482814de0c4bdf7c0872d0a2a663b1b0643',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/reader.css': '20ae425a84157c2d478241250975e74fca8938b47b85c5414149710ff4a3538f',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/reader.js': '202d3ad200accd89a1484fe64610d9bc8bb4544c14c3f51522ba74f965b332c6',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/render.mjs': '415c8c0638f42abc3b96f1b105453780678f1e33a9994f844cfbe4833670f25d',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/revision.mjs': '29032cab30c03b2e4c48730f40175e0e59aa4794893c02e5ae38668776c18288',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/sources.mjs': 'c6aae2ef90b6e49d16c1ccd5cfc5351a7716b8f9150e1c261dbd6ca8b8ca9ab5',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/validate.mjs': '4e14063082b4bced482e0d2f771de5b29ef805677fcc354dfd283b9e16bd1b0a',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/LICENSE': '311bccc30de6f7b9cbfb64232bb0c911ccb2191abe316550813ae25b2c7925b9',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/README.md': '47cb1894b1d248c49b7d79590a97fba294b090a7f2bac178a85baa79f2dae0d6',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/3DKXF73K.js': '5901afffb8349d0cb095e93494e8d3f36f09497b28a9255e066c52b6ce0a6c31',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/42UTT654.js': '365a5dcd61413ed715d375c053466ef89652aaa5065214720045d22d3198d7ed',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/DKTLEL5E.js': '91864eed78a6a3cc9791d20fb9b61fd8f458c12101662883cd23e755fd2a4cb6',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/EEIX5ZYH.js': '1e097466abf989151f92368e6ff7cb463e2ae191724e307ca2d004a58126b651',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/EJ5KOXYD.js': 'cb84c22da57a11eb988d4e671b12ff17018923619883ddf49cd0b0ab270c4bbe',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/GUJTEFZK.js': 'e8584ce5872c50c6370efc1fbce911848506d84ff6fa88e4f079f412b5e2f068',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/IZOKQ2GT.js': '80d3ebe446ae5447bf88c7f01b762478f51ce8cdd6e270b90f4b58534fc363f8',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/L4LY553T.js': 'd574102b3e5499e752513c2ba75f152cd447b9f81d877ddffd37faed0e7dae16',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/MSKIJHB2.js': '94317f9dabbe5793c8ed57a298b5a68474fcca6c62ecd07fabd9a3c6f15d3e23',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/RVARI57O.js': '3dc7661b060578920eab83aafd1fa261886e7e331d44f8f5d2f34bd0804027a3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/UKSIWDDN.js': 'c0f5a984eaefaefa550d525670624e9d426bb7280ba33fcb5f9fa8adca804fc3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/UPTXNAXN.js': 'f2fc18109dfb5ca72ea43c7951c4ce36d20a890b2fefb2d531fa751aa9911b87',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/XTDUIGUI.js': '1ed02bff674691de6cb6ce6b3863fb021b1508f33b992515faeac876d0716c39',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/chunks/YAYTP6L5.js': '9246835c2b1544ab95dd1b89b7ce4cfaa2a89aa26873f3d52f7e4a17ef957da6',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/core.js': 'ac428c1ca244f030f363e0d0f12e623df92c1439d2a211310d1ff73f0ed224a4',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/pie.js': 'a2bc92d2f8842b476cdb8a039455493db2c71d6a4e3a1b3dc97cfc1f409056d1',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/quadrantChart.js': '9ac8fc714b3973854efdd960fb6831c973e72624bb9b0bc091ada8958794ebfb',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/radar.js': '379748e709992f9e242028ad4a1b103f75ad693a84331c8fc33df0f258a7a9fe',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/sankey.js': 'a789e591ba81fd434418a64561005caf50760f11cbaa9d4dd589e777bbfe8e36',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/venn.js': 'e4bc9943916a8ce8b07d0848eda99d38f7e8334708998a5d951acf27a5f4a059',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/vendor/pele/diagrams/xychart.js': '817de14381d9ba413dc70947824ff2538ba532c232592035a5b836094434e4bb',
                                                    '.agents/skills/codebase-wiki/vendor/archify/explainer/writing.mjs': '1030bc5b09f932e805f87390d8b51a1a23bc8dab2cc02068873621e26da8781f',
                                                    '.agents/skills/codebase-wiki/vendor/archify/locales/README.md': 'f1f59d12d490927bfdb804b1a71e76ea057f2ef8dc1d98f9aa053343e0f80056',
                                                    '.agents/skills/codebase-wiki/vendor/archify/locales/ar.json': '4a8d5c821a16fa94c97b68784481841c323e288d841acd84ac8415c063483a9f',
                                                    '.agents/skills/codebase-wiki/vendor/archify/locales/en.json': '1e8b43d8ba6d8ae75c2b393b2edb43cac5e142f33cbc2d1a2351e0e8baf9e1aa',
                                                    '.agents/skills/codebase-wiki/vendor/archify/locales/es.json': 'f2b971994cb9f7091758e605931b4b4959103ed0090916fe281bfb2f2e1e5cc7',
                                                    '.agents/skills/codebase-wiki/vendor/archify/locales/ko.json': 'b7f2be52c61e4ced665ea62bb0670b4c2615a6c706127246a44bbcffdf65f8be',
                                                    '.agents/skills/codebase-wiki/vendor/archify/locales/manifest.json': '9a377676b5d16f97a6a1f9326aadbb447321e9ceb5744718181796ce3dcce0d8',
                                                    '.agents/skills/codebase-wiki/vendor/archify/locales/zh-CN.json': '83d870452e9ff3459a3cae88be6900d9a98b268e6cfba94b608a7c10f484e485',
                                                    '.agents/skills/codebase-wiki/vendor/archify/locales/zh-TW.json': '0db367aec82cf92b08d4335d5ed021480801f7ae79b1e2c1a0c79b27d4eafb2e',
                                                    '.agents/skills/codebase-wiki/vendor/archify/migrations/workflow-v2.mjs': '0eec02057b8490afca9b093de5ea6e636c7fad2361cd28a04cf2f3e4b6197434',
                                                    '.agents/skills/codebase-wiki/vendor/archify/package.json': '8b4afe00581e6c08965c9dfc51fab8689989060663209f95c73cb2ab6d36e214',
                                                    '.agents/skills/codebase-wiki/vendor/archify/recipes/scenarios.mjs': '1e93ba15d0782be535251bfb406cf8cc056291d84d77d33ca9dca01df743528f',
                                                    '.agents/skills/codebase-wiki/vendor/archify/references/architecture-layout-repair.md': '6c90caa232c004fa43b8770c745b83672919deaf8909f2592a3ad5fcd4031953',
                                                    '.agents/skills/codebase-wiki/vendor/archify/references/authoring-contract.md': 'c7c9918ee28e213defd4cb504f0440ae366a8db4665938d2a0db0b62da565901',
                                                    '.agents/skills/codebase-wiki/vendor/archify/references/authoring-defaults.md': '11a2c60b31cb8a4bc19e83ff2e8351c1b5af93cfa091512e6d053a13288eaf6c',
                                                    '.agents/skills/codebase-wiki/vendor/archify/references/brand-marks.md': 'd6e1a6ceafd07e48f27caf01655ea642365a5416ed0543b4022ca62750b58f0f',
                                                    '.agents/skills/codebase-wiki/vendor/archify/references/delivery-contract.md': '0e283a418871a19c7adcc493c461ae6180e9b233f14ad95a19a9c15e109d2415',
                                                    '.agents/skills/codebase-wiki/vendor/archify/references/explainer-authoring.md': '722c126f05192da499f75468e9c1b3001daa4a844894ebf45a854b6687a4af18',
                                                    '.agents/skills/codebase-wiki/vendor/archify/references/repository-authoring.md': 'c1648fc0c1b85a3a9bfbf3a8919dfa741ff0b5a55ea310d1fcacbf6ee837e139',
                                                    '.agents/skills/codebase-wiki/vendor/archify/references/update-awareness.md': '16b437a47790fda48f0e74f6aa053715fb06b6e8cd1ba994d1c01ffefa12a76b',
                                                    '.agents/skills/codebase-wiki/vendor/archify/references/viewer-runtime.md': '7d35ef52a8f47e77e8ec827cea7c71219bf1aafa53b5ef72ad4f1e1437f882a4',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/grid.mjs': 'f6de99c32436feed3378b0ddef516bb4732ff27a89c543b50635d4d14a15a55a',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/labels.mjs': '3a0066a987d8ad20121d0f7261d8bcfd3659443a335ea5e47938e7779ae12d31',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/render-architecture.mjs': '50bf6f0748446ba99c4236e29e2e39755d5a2b8894fb598f104f7b3107063ca3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/architecture/routing.mjs': '908ddaf85caaa2d5d4a17c0544489ad9500614914c64a1d2ee2b96c4cc9ad4b3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/class/README.md': '33074161e184a98dbb2b65d0ee308779b216a3c97dda4dfaa2bd6e2fb2e9f526',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/class/render-class.mjs': 'e4943c1e91062aba7c72715e4887165f03908de03a1c99dc71f296bb0d1214cf',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/README.md': '3e9c8368e5aab1e686817745628d6da6e584b5009973ae1ee8e4fbea1f324ba5',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/dataflow-compiler.mjs': 'e27a9b69876927b7285ce14569d22b92e32e8173fd953184ac13a8a02408e257',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/joint-label-routing.mjs': '8d1fd73d0d6055f6c551dcbc7ea3b01e4b801216c3101b2246e4172a564beea8',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/label-capacity.mjs': '187af128f09630e512931b22bb301115d2a4d72c925cf02d3fc4736fb1846cb9',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/dataflow/render-dataflow.mjs': 'befc8bdacd86c07dd0b65a4b9635632a1246dd8dae7cb98dcf6d31dde361da2c',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/README.md': '2dce4b5da474d2b1f4190d34f5f3b625e2a479460da8ee89b8dbe0481e9245f4',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/grid.mjs': '1aa4644d8ef13fdebe5adf48377c0755222a0288f6cc487faf052d7957a78a32',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/erd/render-erd.mjs': 'ed180a39c00bec377bde0c48c8af798bb93e97d0cf006dd321a9ba14d5c50d7e',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/explainer/render-explainer.mjs': 'a646f6e5450bfcde6bd0aac23487d0f9d7feb947b307079f9a6f2df27087fe93',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/lifecycle/README.md': '42aa4d37721661d1f59babb7e6467d910c7569d8573add2679c04942f5ebd72a',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/lifecycle/render-lifecycle.mjs': 'b700af01fa3848d7dfdf492b9efaccc7b384e6ad509a75bf9ac9af2038e4efc6',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/sequence/README.md': 'd93cdf05140ae60f8a5df495da5cd5c9dc492f2338760c53626f3943454d00b3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/sequence/render-sequence.mjs': '249689c4de5636bf7d746a04b3369f5576b91f76ea533502b313f943da4a8a95',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/atomic-output.mjs': '3e0031540454442120046a54c53c39e56feb231264fa2a3ad25ac53523d4e58a',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/automatic-labels.mjs': '3f3b63cd9cfd242968a739ca703291d7788567ec5699b5e7d6a11a4079e15917',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/brand-marks.mjs': '87436fa956c98dc9bbabf826d5f254587c1b3e7a829883f4098e04c62f4b5345',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/cli.mjs': '9df5e6efb3dddc50b72d0daf3ca9d2b611bab31c5f1076f6769bd94999c5688c',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/desktop-readability.mjs': '55ee7aba702d7883a08b6e54b39b00d5a17918a0c6bcf0c0fea19034f4de8990',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/diagnostics.mjs': '4635119e65f77f28f0a81c038642c7d7de318ba9400073f37decd59df258dcd6',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/engineering-profiles.mjs': '7e99f9d5423f66cc9ab6224da56dc2d5aa6c6faec29178034794e9db6b5b2889',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/generated-brand-marks.mjs': '0f157d229c12df6f53763a3b88684baa5803a52484c49c4d34ec40b8743beea2',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/generated-validators.mjs': 'f9e6d4f4ef5c5ab98013563c7ea1d27d58c67111832bd4167989dc0c88405181',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/geometry.mjs': '818f6c000595f11a915cce2f73b5deb1a82ececf6c578a22bee70099988ea7a5',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/i18n.mjs': '1e6601157babd70c455dcddc93868f4665e56e7e723708d95dcc791dd1b636b9',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/layout-report.mjs': '979da7226c5080cb16fb352236d5705cc79c06c15d0a3550b95963af02c63b6e',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/legend.mjs': 'c33fcb54cc5aa60d788154036daa165f85d2e06d28aa9f1d4a73705fa278de70',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/node-card-style.mjs': '80a0d473b936ee198e73cb89addd43a6344fb81da94f9fc88c53ae759cbf748d',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/output-path.mjs': '7422139101abd93493918898a97bed06f2212bfd411d3514cd229b6d57a3797e',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/owned-temp-directory.mjs': 'fb94515f8cd4b6b28799a7367745235822e2169534b8200791600ce7c3953a0e',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/path-semantics.mjs': '4ef002af9061c06634a07de6d199fd7d13e6c50561c792fd018118bf3e065f52',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/portable-path.mjs': '26130cbcdae9b9f082486aeb5feec9c5fe57905d2ed8e30c8081b9710e2e8ac3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/repository-evidence.mjs': 'd1e14f82ba07eb4df9fb0986b4d0c02110d1eaa05a4454f33e92bd1e5dfdc8d3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/repository-location.mjs': '344044d8240a093919894bd63278652bd01b3717c5b49fb174a6f77bea28b839',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/route-quality.mjs': 'c9cb9aae3a1623667f0490ba755bbc0ba57e5957e7ea56379d872eb1f2bb2090',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/sidecar-path.mjs': 'c23cac8bcc265a74e2920c58d0968d1ffa06c1328bdd9cfd07755d4df2f22974',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/spatial-grid.mjs': 'e728bf6a729972f95ae09e368ea370490d10ff94d49debe2fab2e9bac923ee1a',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/svg-path-analysis.mjs': '4c498ef5ba090a2d658c2ce3d80145f4cc63da9462f547b621206250096957c5',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/text-fit.mjs': 'ebd499072ef4fe31c9aabf45a01c204a9c2c142d45f087c3240673f90f477038',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/utils.mjs': 'd0e8692b8acdc6993578c5d4aeb67065effdf5bf4cf2cd127bf561c677af38f5',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/validator.mjs': 'f5cf5b9aa3623a456e9a07f0c5f08fe09a0a67d3ba356e32937c3287c75c3bc9',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/timeline/README.md': '377cb185f8ddfca2a0349d122e736a6fc832d5c8e0555039f0e0bcc4f5038c86',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/timeline/render-timeline.mjs': '125fc65b2cd2ac725a3ad655f4dcb8f14e158e21d04af72924839830181e294c',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/tree/README.md': 'c1afbcb94e026910987199776d76896b58b7947db2f94d90d1da608e44ca9a35',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/tree/render-tree.mjs': '4e2ba7d4a3f567760c3801e7439bd18fa28acfe51e581479bd56ad549e240b68',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/waterfall/README.md': '13afed9d91d02bdabea0b920c23cd6ee851a42e53d30e80042e2aee4f845ecd0',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/waterfall/render-waterfall.mjs': 'df95d32ef3b790c9b830f5e7a5741d71ae14b9f602d65db84bc60235a74d3290',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/README.md': 'd6f13218145cf373fafa6005eb718c1564a424b486253048b11d242c33c445aa',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/render-workflow.mjs': '304df0df006c44ab01ad534f34cb48cbe163f7ed2e7e2e8490dfee88827d3aba',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-compiler.mjs': 'a84fa7570341166e9190892b4ab9bd5fd1ac63290cc9ec5a48dcaaf8a4183a3f',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-migration-geometry.mjs': '47729f32eae163c05c249cc0a663949fae745a9c74fe9548c83eb361b31e285a',
                                                    '.agents/skills/codebase-wiki/vendor/archify/renderers/workflow/workflow-placement-repair.mjs': '3ee6e83c3a5279e1af2b06db39fd39c3348264b2daa159a94cda3e1d8de5ed7c',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/README.md': 'dcb6e86f3d1591004c669764ec62558bd01384c2e9155bb82d8a3be1c3842e05',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/architecture.schema.json': 'aef992b585a18a4016b8207254fe43a6227b0d45322a1ba95e0f69a80fc8f8c1',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/class.schema.json': '0ecfb9948563166c4f23df784d618ddd93f003ee61402a9349c5f63b0284ff2a',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/common.schema.json': '3bb6bde1122ebc1d47f73cf12400015baa0c7e5650e5780b0e89773d7ead4def',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/dataflow.schema.json': 'f01b2faafa5fd6e300f6b5045eeca70f70226552411180442d6e528dd45172f1',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/erd.schema.json': '83aef0349f3cd415a00da4ed30c7864056dc9599627e004e6b7168ad4149ebc8',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/explainer.schema.json': '9fc54042927602b1c37dd130061989f7d9a90718888ad75943275be2fd7d1371',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/lifecycle.schema.json': '151befae29a68833ba26e7848769e89ab9dc71fc5bba234a91a62307338cfa49',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/sequence.schema.json': '97af565f8b6d8fbd4b5be40ddb52f4943accab2cf4f386d695e800d367dd4f89',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/timeline.schema.json': '4a657251d454bde44ef4697c960fe7503eeb4db4e50f9540c7e2d54046dd0769',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/tree.schema.json': '65c794a1f522ce336afe787bd59adb63a81f57a5bba3ac266f2bae5c3a07b8c3',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/waterfall.schema.json': '7c3000534b491ce86b96ace528e9bd5a453ba3d14294a724da3ece4bd83b51f6',
                                                    '.agents/skills/codebase-wiki/vendor/archify/schemas/workflow.schema.json': 'e13a1ce3b841376c8c6f6b9cb8152f8c0c7d70a77a2960fecdfe9025de83dc25',
                                                    '.agents/skills/codebase-wiki/vendor/archify/scripts/check-render-output.mjs': 'dcfb6c8eccd08bd7ce4b9fc1928cd4c3a6794b49a512e0afa1aea87e1e332195',
                                                    '.agents/skills/codebase-wiki/vendor/archify/scripts/check-update.mjs': 'a1ed8be99a484d81964c9d66938f813fb3726690aace3e982e777ea8bca5ebbc',
                                                    '.agents/skills/codebase-wiki/vendor/archify/scripts/delivery-update-child.mjs': 'ec231c992ab9b548c735698f209cb350d4b137aad2a5e8cb1374e692b6b38064',
                                                    '.agents/skills/codebase-wiki/vendor/archify/scripts/render-examples.mjs': 'c2c99c4153cf21f0526cf3f041c1d81716017be182d404173f8961fa494e8c8c',
                                                    '.agents/skills/codebase-wiki/vendor/archify/scripts/update-contract.mjs': 'b6eb5e18ebea770c0a0c2cf2ba45d122d85abe61e94b9a5426602a9f84910b31',
                                                    '.agents/skills/codebase-wiki/vendor/archify/skill-release.json': '1ea25551e0359e547267d40e83812ffd1a7bdf7398826b65f2a2fcf1a11ba596',
                                                    '.agents/skills/merge-reviewer/SKILL.md': 'c3c58b490d50783d8aee0049cf2cb6c2345aa3e02b2128cd333b08cecf5f9b81',
                                                    '.agents/skills/merge-reviewer/VERSION': '3b2234b65d3aa488b122baba61669c187293385c0c348b8c80a775459ccea55e',
                                                    '.agents/skills/merge-reviewer/agents/openai.yaml': '66e231642ecfc1a94232e894c5935b21bfcc607650c8e6413740def641cfd104',
                                                    '.agents/skills/merge-reviewer/capabilities.json': '33790445834cebeadbc69b9ca84ee0f8ac1a71cfaef7393b927cc25890292149',
                                                    '.agents/skills/merge-reviewer/references/authoring.md': '7ebf2e1b43813fdc5574397f9a0351863c9543f3137c0bc06fca2b43cde79111',
                                                    '.agents/skills/merge-reviewer/references/contract-boundaries-v1.md': '6239cc9d2bb2f760f34f6df403aa10947e8c0a5bbb09849f2124f716f05bc061',
                                                    '.agents/skills/merge-reviewer/references/contract-boundaries.md': 'bf0d6cd60ce242f0955bcde694c836022f32f8f09cb85d2acc03793a74f4a0b9',
                                                    '.agents/skills/merge-reviewer/references/dependency-review.md': '9a3103b76aa796f9c184d8d17982c8529e5f66c7f8363cc3fc006756b4cdde77',
                                                    '.agents/skills/merge-reviewer/references/paging-workflow.md': '6415ff3f262e81153b725b083e1a0f9b81abfd17cb47aee5f299eab970d11461',
                                                    '.agents/skills/merge-reviewer/references/report-style.md': '55dd6cf690c8a07eca8351d5ac53053b31612cde5c4305e88d7a19d54a580565',
                                                    '.agents/skills/merge-reviewer/references/review-rules.md': '395decd126bc44e9ec91ea921deae2e5a1ad1d24205434e66e637e3c404b1d55',
                                                    '.agents/skills/merge-reviewer/references/runtime-controls.md': '1958e9533c34e3fbf054613a621f9d3a6752ba19b2f6ca08aacb5897c88531c1',
                                                    '.agents/skills/merge-reviewer/references/session-workflow.md': '4bc1c82e2ab59aaa69701c0c44abacc8c350d4fbe27ac7c88827bf64a94869f3',
                                                    '.agents/skills/merge-reviewer/references/usage.md': 'f0594e83ae4fd811e711e8ec462a94e1e599042e9aa2ca6a13c136adf39858c4',
                                                    '.agents/skills/merge-reviewer/references/workspace-review.md': '5ec4661c2dfd786a89b9efce785f9e742e646cd44d5162390b7371bdeb0e6023',
                                                    '.agents/skills/merge-reviewer/scripts/contract_boundary.py': '5dda86b6a17f0120594ef6a77bf8a0e8d68fd358e707a3752e44cd2f5ebf7785',
                                                    '.agents/skills/merge-reviewer/scripts/dependency_formats.py': 'ae885fe1b5c3efd506c43d79fc5965f0ae7591e6291178603cc60f2282f2c113',
                                                    '.agents/skills/merge-reviewer/scripts/dependency_gradle.py': '0be12e1b037b36c57f2d6b27aa994a93d4ee4422cec59f6536fd403f6f496997',
                                                    '.agents/skills/merge-reviewer/scripts/dependency_locks.py': '9bc5c8a7dc56ae2826db6898068ce821898c6ace2ea69c37634ec9eec8e3f1a3',
                                                    '.agents/skills/merge-reviewer/scripts/dependency_maven.py': '7c334376437db097d794dc6cff387c86f0671d49d00af1464bd624f7e7fb52dc',
                                                    '.agents/skills/merge-reviewer/scripts/dependency_npm.py': 'ad1b3768d8d9b46ed0cb190fe4af7daf20b554fd6491265356df32bcac279ac6',
                                                    '.agents/skills/merge-reviewer/scripts/dependency_nuget.py': '9435b224113b4ef44dfe1ad639c1482b28a761615f7e97c5871c669bef46f8bb',
                                                    '.agents/skills/merge-reviewer/scripts/dependency_public.py': 'dac97ca7bca62433f6b3f4597aa0ce979e7a897e3d36c69d0a2e7baed2e1d4e0',
                                                    '.agents/skills/merge-reviewer/scripts/dependency_versions.py': '9b33df08c6ba2167092cae4c4377830b650c41972970c67b480ec1f37f1fe6ff',
                                                    '.agents/skills/merge-reviewer/scripts/dependency_web_cli.py': 'fc0fe25f148674ee5c839425d9bb75393b92be0c50628d2b545ee15a298cd838',
                                                    '.agents/skills/merge-reviewer/scripts/git_network_lease.py': '374185d44956222824b89d92d73c03cfad6f9b1c433bb4a94e255a7dd97b7bec',
                                                    '.agents/skills/merge-reviewer/scripts/git_review_context.py': 'b8e4b0fa08c946533e30ce051c0236c9dd55d284d10e664f80585464d50ee2c1',
                                                    '.agents/skills/merge-reviewer/scripts/merge_parent_coverage.py': '6d692d41b19fed8d98c92e74c0024901155117b5e1bf254cd55275396bf028d8',
                                                    '.agents/skills/merge-reviewer/scripts/repair-workflow-lease-native.cs': 'ca180515c08e6195ffdb94320b65621326dc8e1f1e9d08af1541548d7857c53f',
                                                    '.agents/skills/merge-reviewer/scripts/report_publication.py': '6718678adfb1e836086e0fc12114b985c54208d8df353f140b0456d5ae60f921',
                                                    '.agents/skills/merge-reviewer/scripts/report_receipt.py': 'dd5a38bde66441b03cb9527286337b79c1134af0da1a863c7d946dad1447255c',
                                                    '.agents/skills/merge-reviewer/scripts/review_author_operation.py': '5cdba1616a81e0bf6ab71088316ef6f53ce8b1e4f637de0bb09522bef9d2017e',
                                                    '.agents/skills/merge-reviewer/scripts/review_authoring.py': '324ae781270e71b99cd89db6a8dd42db7d7384e269dbe893021874d4c31a1d93',
                                                    '.agents/skills/merge-reviewer/scripts/review_checkpoint.py': 'ff3644b39e467308b2d321cb14a6aec4a0fd4e6469a4c36e523dff21181ae8ef',
                                                    '.agents/skills/merge-reviewer/scripts/review_content.py': '2c6889484c3b5602f4d109e17b62f6be167a6d25d8d181d3f9e0b466a2c657a4',
                                                    '.agents/skills/merge-reviewer/scripts/review_coordinator.py': '7b5c2f2132eb4b356ce202361c4a07bca053aabb7dd5e55c54a5c9bf13bb4c27',
                                                    '.agents/skills/merge-reviewer/scripts/review_coverage.py': '3cfd8432bc9dcf757829a1233c234d00a86ac9ec2fd9378f67d9e3e2cd138e32',
                                                    '.agents/skills/merge-reviewer/scripts/review_dependencies.py': '2d4cfdf02388ffcdf9a186f1405bd3c733fa4ef1c90ef1eb3b7a8943a1e44f37',
                                                    '.agents/skills/merge-reviewer/scripts/review_diagnostics.py': 'e5c48d89fe80b26f05ea0988fad12841ad16adb65c63658fd804d861fa297703',
                                                    '.agents/skills/merge-reviewer/scripts/review_finding.py': 'b6c1f999dc5979f09465140b8d759ae254ae32756755a51cd138f03e358e8920',
                                                    '.agents/skills/merge-reviewer/scripts/review_flow.py': '72115b9d36c68363cfb60a1395d2f9d3992db7bd103939dc5ef9f0211b84239d',
                                                    '.agents/skills/merge-reviewer/scripts/review_hunks.py': 'a676613b871e825536f040a765f9c6787d6f27e6f20b8f85d64a0b0a183e20b8',
                                                    '.agents/skills/merge-reviewer/scripts/review_manifest_recovery.py': '17797b2971ad310eea344ef85c36933c8773fc5e397943aecefeba28fcf17e8b',
                                                    '.agents/skills/merge-reviewer/scripts/review_operation_schema.py': '54c57172518f636e60353d4180cc413c6026d5e8173c0d1ed9ff56e085e2c01a',
                                                    '.agents/skills/merge-reviewer/scripts/review_outcomes.py': 'c39e78bf2dd5d777fb83b210e89c279d1bb3570d33ae69ace94ad87f214e03b8',
                                                    '.agents/skills/merge-reviewer/scripts/review_paging.py': '50f477ac9a413e0706f0bd4925159afdd4e718c48d3617316a637a6555dcaa7a',
                                                    '.agents/skills/merge-reviewer/scripts/review_policy.py': '75994a43edca85100af5062d1da69adc71c3be233f0210e64fa9c0556b4ef57e',
                                                    '.agents/skills/merge-reviewer/scripts/review_projection.py': 'be324c2e40bd153551d2a9c24a182eae3eb38c4a6011a32a2774ee83869bca8c',
                                                    '.agents/skills/merge-reviewer/scripts/review_report.py': 'd4bc4bbcbc8439425ebae172d57872e5e642a3dba175b2ed6902c91cfb5a3f0f',
                                                    '.agents/skills/merge-reviewer/scripts/review_runtime.py': '4690a58ce65ac70e13db1dc9b2391322aa3b1e78f6f91804d1e7d1b14f8d3ba5',
                                                    '.agents/skills/merge-reviewer/scripts/review_search.py': '55347a057937950892852bde644b5d3778c9882fac6aa3a27335e1c8e9dbc2c6',
                                                    '.agents/skills/merge-reviewer/scripts/review_session.py': '11411ad1bd9fb89485d1c1d8a389b6a315d164ba37835662560a376d3e3fa291',
                                                    '.agents/skills/merge-reviewer/scripts/review_validation.py': '74906a08abd0dd39351c54821e4868f2b47d9b7d5b9115538e27ea283be20d55',
                                                    '.agents/skills/merge-reviewer/scripts/review_views.py': '8bc0ed257f1ce38b3d10b85c4444bf42391fb2b23f267aeadc3e3eb10cd33497',
                                                    '.agents/skills/merge-reviewer/scripts/review_web.py': '181c4ff2c17535e2176180b9de8506f80c940235222a80f9d0aee155138bd4c9',
                                                    '.agents/skills/merge-reviewer/scripts/review_workspace.py': 'b15d734b3a65975192b911353c43cf5b496ea40a72c71b88d0b7f410e961099f',
                                                    '.agents/skills/merge-reviewer/scripts/windows-lease-process.cs': 'fc3ec2b804295150b825aa1ce1ef03799d5e1dda17ab8cd0d96d7a5031508ae7',
                                                    '.agents/skills/merge-reviewer/scripts/windows-local-lease.cs': 'a6d5fc292d730bff9c7f4b36ad8a7e5eaaa43c58ce9124c636ed5b140ca1ab0b',
                                                    '.agents/skills/merge-reviewer/scripts/windows-local-lease.ps1': '82bab331d3fc26ef537c59bc97d1670e193ab61f0f2c20eb40989e42878dcc0f',
                                                    '.agents/skills/merge-reviewer/scripts/windows_local_lease.py': '7b6a8d45245044f767ca2fc04d9ebdb3855be9d0515007d78afca3ca8b8c325d',
                                                    '.agents/skills/merge-reviewer/scripts/workspace_report.py': 'a90c13055edc9b36ececf48ece32684e0be66fad91375e8c92f82b44c2a67632',
                                                    '.agents/skills/output-style/SKILL.md': '81242c4ade01f2fe1dba1a83cdacfb3eae9225da71d414b57f383454141452c9',
                                                    '.agents/skills/output-style/agents/openai.yaml': 'e12a71c6a619ca42cb29bf553959c83ee428cc3e0224e9c3890394a0a4c7c3a3',
                                                    '.agents/skills/output-style/references/examples.md': 'dd4ef423b59527199e5edb4de75fb0fba4e43d12704bf6d0cfa9c3dffa51c61a',
                                                    '.agents/skills/release-reviewer/SKILL.md': 'd600a1fed772d6106fc17f22443a834e9fc72b43b379add819a18544079cd3a7',
                                                    '.agents/skills/release-reviewer/VERSION': '355a2e14f6a7f2cb387d9d3b75a3550980d020ee1d005b139b62290c1645068a',
                                                    '.agents/skills/release-reviewer/agents/openai.yaml': '942fe9ffa49d82c5ad1380d0cd960f0d37467c8bcea99f99fde67bbe1b2acfee',
                                                    '.agents/skills/release-reviewer/references/evidence-workflow.md': 'c2c12b4e84cab5c445c641a5aba9c108709a79b294f28499d8d40a40db456fd0',
                                                    '.agents/skills/release-reviewer/references/fast-session.md': 'd3a1e7e72de26be43658a7e7022d95ed9f1cca86e8f0e5c4a048db506cb1d7d2',
                                                    '.agents/skills/release-reviewer/references/group-review.md': '7cbde2721a05af396a955d335fc26025a07cd8e6afc9546cc7b844ea06c0b91b',
                                                    '.agents/skills/release-reviewer/references/report-style.md': '4234adaa275f000632407140dc8a5c04a57e8eb1c75d62fab61ade239a35aacc',
                                                    '.agents/skills/release-reviewer/references/resource-checks.md': 'f95a45a24cf1187abba56146a46654db11054f8de44a780169b6246a6dd2e93a',
                                                    '.agents/skills/release-reviewer/references/review-examples.md': '4b52716742db6e8ddcf9f6abeb0e7132c7a3505f917955b923db4dab9d1bfd11',
                                                    '.agents/skills/release-reviewer/references/review-extensions.md': 'c1fc2875748ec20c176d2afe37c5e6fa7fd76021608546e133aef70f1d1ff1bb',
                                                    '.agents/skills/release-reviewer/references/review-rules.md': '61b36f1d04f4c6bea480c817dca8e053e762d5b62d3a23dad1594dd2abe6f7e4',
                                                    '.agents/skills/release-reviewer/references/runtime-controls.md': '0faca777276ae0b47eab941c2472f5c3be0971db3c65d81df8c748c63ba8bbf1',
                                                    '.agents/skills/release-reviewer/references/session-details.md': '4cbc07d44edc2c7e302affa4eabc38bf5926fcd307d905a44ad9410fd605109b',
                                                    '.agents/skills/release-reviewer/references/session-workflow.md': '4f5be844a5199339bdf5fd46750c1defe73539db51a22f9bdd6b2b8d9d62e59e',
                                                    '.agents/skills/release-reviewer/release-capabilities.json': '8fc329db2e2cd94251eb2ad6e046c23913f9f0a794f94fb64dc7ead70e6f3c43',
                                                    '.agents/skills/release-reviewer/scripts/chain_review.py': '7819d6742c7f5f8ee4f437e9741dd02f70ece93fb86e7a2080077c10317b86ea',
                                                    '.agents/skills/release-reviewer/scripts/coverage_policy.py': 'cc036e79496c88e018befceb407205d75b7cb4bafda71911af2959842982b2d1',
                                                    '.agents/skills/release-reviewer/scripts/evidence.py': '8a4bac32deace08db0c9c9150368d8bc2094fb023465a94bc7c03fa9db453c73',
                                                    '.agents/skills/release-reviewer/scripts/frozen_evidence.py': 'df8a10dbb0b713822be89e7c3c79d1f9a307afec101f929065293a8c08af4eb6',
                                                    '.agents/skills/release-reviewer/scripts/git_network_lease.py': '84422b5739531a674f6b8fb761b9769eb08dbc2ef9e7ca3b8a4acf85a9858f51',
                                                    '.agents/skills/release-reviewer/scripts/git_review_context.py': '64ccc40000207e4016b46c87f9a99542d0955a29fd4268181e88bab3dbc6fdd7',
                                                    '.agents/skills/release-reviewer/scripts/git_support.py': '4d453afb7bfe9ca1bafad1d2e41ad7c5a6d9c83f64b15841be203b7c56411638',
                                                    '.agents/skills/release-reviewer/scripts/group_context.py': 'dad6acceeaed516a5adf8722e74d8c0febfe597402236fb6ce3b68fbaaf2cd3f',
                                                    '.agents/skills/release-reviewer/scripts/merge_parent_coverage.py': '74bd4f88ce9732cf412381d52f7678f235347a278eb08b0677eec8c947980a4f',
                                                    '.agents/skills/release-reviewer/scripts/release_candidates.py': '9c37a73cb47cf272916914e3cdce3535bd5848968919cef94d6fd6a49d8a3687',
                                                    '.agents/skills/release-reviewer/scripts/release_report.py': '39f8039e395fd0961c30213d15e85aec44e781f348872f8746c6ded64bed0b38',
                                                    '.agents/skills/release-reviewer/scripts/repair-workflow-lease-native.cs': 'ca180515c08e6195ffdb94320b65621326dc8e1f1e9d08af1541548d7857c53f',
                                                    '.agents/skills/release-reviewer/scripts/resource_rules.py': '0f6b950f3314233bc927bed98fa6c4fde31da9c72b46aed031414457c077ea4b',
                                                    '.agents/skills/release-reviewer/scripts/review_coordinator.py': 'ebc0231c3c3510c340e3fa866c011728b75fd16442e57909288fb1acbebfbe7e',
                                                    '.agents/skills/release-reviewer/scripts/review_flow.py': '222fab498da0b22e3af07095e2d9cbb3cc5fa7d81a189427d3154e1dd9528ce6',
                                                    '.agents/skills/release-reviewer/scripts/review_history.py': '6b5646198b4b571b58a221728eb67ebd9d3685ae9e428a9c40a61c0defa9e58c',
                                                    '.agents/skills/release-reviewer/scripts/review_paging.py': '7547c3692a8eca3e253c5077ad2363d401b77c3f580751dde89e66d523238a51',
                                                    '.agents/skills/release-reviewer/scripts/review_readonly.py': 'c4c34062e04df454bcaac93a49694a9720180a353211657d253b0a023309fea8',
                                                    '.agents/skills/release-reviewer/scripts/review_redaction.py': '46afcd3c6fcb81105d6ef5fbf96dd33a526d9657e508e93cff535303a83b2e4c',
                                                    '.agents/skills/release-reviewer/scripts/review_runtime.py': 'fb8fcfcdec361518816ba8d76041ab31230a148ba6853bed82ec185833d93cbb',
                                                    '.agents/skills/release-reviewer/scripts/review_session.py': '8c5ffbad1eff994e72fed6801e7f775496828ffc963a65e7903ceb8ec615d38b',
                                                    '.agents/skills/release-reviewer/scripts/review_sync_refs.py': '694dd0d3d5037e5d2652cfe4d0e747f7fa5168164170e0ac4c86aff6bc158ead',
                                                    '.agents/skills/release-reviewer/scripts/review_worklist.py': 'df4b3bb3538e8ac5f23c3613e9ccfb0b0570b1466bbeb8360c1465332fb71e88',
                                                    '.agents/skills/release-reviewer/scripts/rollout_review.py': '64e726edbf63b70f0f186cd230a44a60eb29cce8e59e1b9e7639a7a4847d959a',
                                                    '.agents/skills/release-reviewer/scripts/windows-lease-process.cs': 'fc3ec2b804295150b825aa1ce1ef03799d5e1dda17ab8cd0d96d7a5031508ae7',
                                                    '.agents/skills/release-reviewer/scripts/windows-local-lease.cs': 'a6d5fc292d730bff9c7f4b36ad8a7e5eaaa43c58ce9124c636ed5b140ca1ab0b',
                                                    '.agents/skills/release-reviewer/scripts/windows-local-lease.ps1': '82bab331d3fc26ef537c59bc97d1670e193ab61f0f2c20eb40989e42878dcc0f',
                                                    '.agents/skills/release-reviewer/scripts/windows_local_lease.py': '7b6a8d45245044f767ca2fc04d9ebdb3855be9d0515007d78afca3ca8b8c325d',
                                                    '.agents/skills/security-reviewer/SKILL.md': '29e3875b127a82b4faa82ddccef6e861b7b2d09c83d52dda7f8dd72dd6e966cf',
                                                    '.agents/skills/security-reviewer/VERSION': 'e9dd8507f4bf0c6f42458e41aea833ad0bd3f6127272335eee9bf4d58541ed67',
                                                    '.agents/skills/security-reviewer/agents/openai.yaml': 'a7c353973e0dc135eec9790985a24c1ef0fb649e4cafcc433804ce264f6f0075',
                                                    '.agents/skills/security-reviewer/references/draft.md': 'e0cb89cbe4b1af23a25bee47ddc60966b79568c80652bbe68de7e4b48f46e96b',
                                                    '.agents/skills/security-reviewer/references/review.md': '46933980697517383471307ad65c4e24412ea43a3754118b72692a378cee209a',
                                                    '.agents/skills/security-reviewer/references/session.md': 'edc2306ff3f45f20c61b4f024f7895d4c4f19ef93edd6e7d9567f10855e7c7a5',
                                                    '.agents/skills/security-reviewer/scripts/evidence.py': '07b54636d8fc24c2d82dda22c1194d52655d11079ab51a62e176c8af222fc17e',
                                                    '.agents/skills/security-reviewer/scripts/report.py': '8fdb72145b38ae3f8c2eb6f76dee83fa3b9544f9d6ec825f1ff5083b0054e81f',
                                                    '.agents/skills/security-reviewer/scripts/review_session.py': '2d7797fe263e4bb7b5287e519562e36da1ea9a8e1d8f935cb95f098a58b12d0b',
                                                    '.agents/skills/wk-build/SKILL.md': '38a190603448bd08f41a8e2dbaa1d2a8339022a23b29d550e7f82f8736401e7a',
                                                    '.agents/skills/wk-goal/SKILL.md': 'f47bffa368fca6ccbd439ad7d6b82541da969bd6aaf67e0d7e4bb88a90518d30',
                                                    '.agents/skills/wk-plan/SKILL.md': 'a8825660a00c7ea88f0af3e52666066dccbc1e35edbef55896d5abe2a4d7689b',
                                                    '.agents/skills/wk-project/SKILL.md': 'd424139d0eac06aa65b8a6581ccc5ef824544511cbe573fdb637526990addca5',
                                                    '.agents/skills/wk-verify/SKILL.md': 'bf52cf08d3baaab36412bd531dda12517a358e41ce634a1a48638922ae2b0518'},
                                          'overlays': {'archify-no-hardlink': {'added': {},
                                                                               'replaced': {'.agents/skills/codebase-wiki/scripts/wiki-visualize.py': {'overlay_sha256': 'a22e56513d2283988e37eb41be3c6adeb4c6b9dbf04f3147ab95c0389e51153c',
                                                                                                                                                       'upstream_sha256': '278e2b392306145f92bef4994c01cefca7379be1eafdd040cb5a68aa3a291029'},
                                                                                            '.agents/skills/codebase-wiki/vendor/archify-manifest.json': {'overlay_sha256': '980418e6284e6e434fd7b9c69105c394d7710f4f06f204f74df843d299358b38',
                                                                                                                                                          'upstream_sha256': '15c1b258d6958b964d4bf41f87e596e79ff5751cb438173c6b4f95bbad519509'},
                                                                                            '.agents/skills/codebase-wiki/vendor/archify/bin/archify.mjs': {'overlay_sha256': '175906c2287e86667ea7b23c829d2beecf8d62c920cabdc81579ee1cd8395206',
                                                                                                                                                            'upstream_sha256': '3cebcee3fa339e3b98deacae8cb9a5570525e003d8823368d304d904ba9ceecd'},
                                                                                            '.agents/skills/codebase-wiki/vendor/archify/bin/finalize.mjs': {'overlay_sha256': '8eb3fbe4724962e1bd02a9e47a54315c87697167f99500fad49cd8ac65886f64',
                                                                                                                                                             'upstream_sha256': '766e053afaeaca8045b8a0558f50cb6b685dfe21cb9d00e7776d407d6db364e8'},
                                                                                            '.agents/skills/codebase-wiki/vendor/archify/bin/visual-check.mjs': {'overlay_sha256': '394ef7f4a5aa64592395c12f3dcbf5013f3961a5074cd8ce00e5c2a05e208469',
                                                                                                                                                                 'upstream_sha256': 'b921fb7fbd826b487d6560324a75c933e26df24970bf5f992809b41c18c9b14f'},
                                                                                            '.agents/skills/codebase-wiki/vendor/archify/renderers/shared/atomic-output.mjs': {'overlay_sha256': '3e0031540454442120046a54c53c39e56feb231264fa2a3ad25ac53523d4e58a',
                                                                                                                                                                               'upstream_sha256': 'f804d66d1801ac2dadc9d0a4c334645cfbb7a8cd1a7de112ddfb952c056a580b'}}}},
                                          'payloadSha256': 'e5759be45cf331256020ccff669b2e39e85cd72766078a5391e3d8796db28dc8',
                                          'profileHashes': {'group-instructions.md': 'faa177679ae94d665748e71f5541223399f50718909ac37ed1f95a576db249e2',
                                                            'legacy-cleanup.md': 'ab8ff42786a77c18dc0d530225f19d8c16a1f900f77b72b867595fcc1d75ac28',
                                                            'profile.md': '7d8ce36e5c57191f266a3a35794e8360939472405e147bad5b837e9470f08722'},
                                          'skills': ['codebase-wiki',
                                                     'merge-reviewer',
                                                     'output-style',
                                                     'release-reviewer',
                                                     'security-reviewer',
                                                     'wk-build',
                                                     'wk-goal',
                                                     'wk-plan',
                                                     'wk-project',
                                                     'wk-verify']}}}}
WORKSPACE_CONTRACT = 2
ARCHIVE_LIMIT = 80 * 1024 * 1024
EXPANDED_LIMIT = 400 * 1024 * 1024
FILE_LIMIT = 64 * 1024 * 1024
COUNT_LIMIT = 12_000
ROOT = "workflow-kit"
MARKER = ".gitlab-workspace/tool-manifests/workflow-kit.json"
INSTALL_LOCK = ".workflow-kit-install.lock"
BEGIN = "<!-- gitlab-workspace-kit:managed:start -->"
END = "<!-- gitlab-workspace-kit:managed:end -->"
WIKI_BEGIN = "<!-- codebase-wiki:managed:start -->"
WIKI_END = "<!-- codebase-wiki:managed:end -->"
LEGACY_MARKERS = ('.gitlab-workspace/tool-manifests/codebase-wiki.json', '.gitlab-workspace/tool-manifests/merge-reviewer.json')
UPSTREAM = {'bmad-method': {'asset': 'bmad-method-7.2.1-codex.zip',
                 'repository': 'bmad-code-org/BMAD-METHOD',
                 'root': 'bmad-method-7.2.1-codex',
                 'sha256': '27efe76a70b5237edecb08ab70c980eea398cdead901ba4341b3cf68ec1db2ae',
                 'version': '7.2.1'},
 'codebase-wiki': {'asset': 'codebase-llm-wiki-codex.zip',
                   'repository': 'code-base-llm-wiki',
                   'root': 'codebase-llm-wiki-codex-0.9.1',
                   'sha256': 'a1ac0480e08bccdff21e9eb65b3c906313abad27c21d199730fa54060b900a53',
                   'version': '0.9.1'},
 'merge-reviewer': {'asset': 'merge-reviewer-0.30.1.zip',
                    'repository': 'MergeReviewer',
                    'root': '',
                    'sha256': 'b355b7793f098a30bf259389b1e43310b4f83bb075ff7a81cf21d4421a8071a3',
                    'version': '0.30.1'},
 'release-reviewer': {'asset': 'release-reviewer-0.15.2.zip',
                      'minimumVersion': '0.12.0',
                      'payloadSha256': '4a3d69ac29a25ed911400fe953fe56e43f872b417e40bd0692761ba2a3048351',
                      'repository': 'ReleaseReviewer',
                      'root': '',
                      'sha256': 'a0f118773395769540fcf02df57ba1f9104964f8f95043210673a953ea0448bb',
                      'version': '0.15.2'},
 'security-reviewer': {'asset': 'security-reviewer-0.1.0-candidate-b76f35c812cf.zip',
                       'repository': 'SecurityReviewer',
                       'root': '',
                       'sha256': '09c1c9c05c47608b2a1a64b6acb8e1e1f877eac6c2c920ab0b8499a9011ed983',
                       'version': '0.1.0'}}
PROFILE_HASHES = {'group-instructions.md': 'a0d87d69442db3fa64918792fbc9f6672a988c86e03e929eedbd8c7612cd43ee',
 'legacy-cleanup.md': 'ab8ff42786a77c18dc0d530225f19d8c16a1f900f77b72b867595fcc1d75ac28',
 'profile.md': '7d8ce36e5c57191f266a3a35794e8360939472405e147bad5b837e9470f08722'}
SOURCE_SUMMARY = ['ReleaseReviewer minimum version 0.12.0 with payload SHA-256 '
 '4a3d69ac29a25ed911400fe953fe56e43f872b417e40bd0692761ba2a3048351.',
 'Native Codebase LLM Wiki 0.9.1 includes the v9 installer, read-only Doctor and offline Archify diagrams. '
 'Publishing diagrams requires Node.js 18+ and a local browser. The Group profile shares one Wiki with '
 'Repo/path citations.',
 'Native MergeReviewer 0.30.1 verifies changed lines against fixed evidence, tracks cross-Repo effects and '
 'compares published reviews. Online public dependency checks use a separate Codex CLI and require verified '
 'search and publisher page events. Preserve the original helper for an open request.',
 'Native ReleaseReviewer 0.15.2 reviews deployment candidates, rollout order and previous findings. Its '
 "report and editable checklist remain in the reviewed Repo's review-reports/.",
 'Native SecurityReviewer 0.1.0 reviews fixed snapshots, commits and diffs. Its only public output is a '
 'Traditional Chinese report in review-reports/.',
 'Official BMAD Method 7.2.1 includes the pinned Codex Core Tools and Method skills, module records, shared '
 'runtime and offline Python wheels. The BMAD component supports bundled and external installations.']
AGENT_BLOCK_SHA256 = '38d84b06fec51350af88bd3490aaee0bcbe83f23d644d0b0efede772cc3f9ec9'
OVERLAY_HASHES = {'archify-no-hardlink': '21a52867fbefc7b3c543d37adb1b8aaf1dfacc1bb1304d2c9d55672f9bb92c2a',
 'bmad-runner': '674ab28340fc43d80e025d79c2ea96a9a400c27227088cb8a409e2655cb8c8e6',
 'codebase-wiki': '281b0c61eefdc71f69edd614531a809289772a2d7365ca34c04449b444ba2bb5'}
CURRENT_PAYLOAD_SHA256 = '1a569b1a9777cec6ecebff5194cb276dab7e1112fccc36c881bea5c6a301baf4'
CURRENT_SKILL_FILES = {'.agents/skills/bmad-advanced-elicitation/SKILL.md': '0d584d6933ec65f8984fb4abb9671c3afae0d4004dbfd0f0f2f93a8eb054e9b7',
 '.agents/skills/bmad-advanced-elicitation/assets/methods.csv': '632153f1c7193c7bbb2d2d89325e96d2be68d15ed29ad663c85e9b03c673d1fc',
 '.agents/skills/bmad-advanced-elicitation/bmod.toml': 'af7b23286bfb0664db9f856caad7da95236b0873e98430380434e907d166ec15',
 '.agents/skills/bmad-advanced-elicitation/customize.toml': 'bf8f2b469335fd7d376d61cca80b973ad8605880b61910852a90640de3e687e8',
 '.agents/skills/bmad-advanced-elicitation/help/advanced-elicitation.md': 'e4c60e9b38245a5359329f2373240df42d23d5444c2966ecb831dc49ba58ee39',
 '.agents/skills/bmad-advanced-elicitation/scripts/pick_methods.py': '2a74cc3e72059b94789e2aacb5c04db332e12caf6920d817e041312ea3be2062',
 '.agents/skills/bmad-agent-analyst/SKILL.md': '89bc01b877057876b20522db2240865e4c3dcdc66f81b101ddaec27eccf50164',
 '.agents/skills/bmad-agent-analyst/bmod.toml': '7bf45d71b9469e85920213e8ccc65d18d2b27c1fdf1870c57d49b8e65af682d8',
 '.agents/skills/bmad-agent-analyst/customize.toml': '48d983396e77a47aa5e9aa2b85e6aa41a45b3d9c5a21849cf9e96d5da4a5a48c',
 '.agents/skills/bmad-agent-architect/SKILL.md': 'cc9555ae77df7526ff286e4bbc4bf9199bfbdeb421b2f38a7f336635c1905623',
 '.agents/skills/bmad-agent-architect/bmod.toml': '8e752582aea053d81ae42e3591d450bb90496dac5f0f903fe21797dbbf301940',
 '.agents/skills/bmad-agent-architect/customize.toml': 'e411328c58d6e21bb4536bfcc002634c1962bc0845088b5e97fd575358c5f55b',
 '.agents/skills/bmad-agent-architect/help/architect.md': '6a8b54dffeb8fac300b29c7e8f71736c41cf680c5a8e1772c9a54ece6fc4226a',
 '.agents/skills/bmad-agent-dev/SKILL.md': 'e7fadeaa37852880b89f1f193452eabeab60ac2b61d669d7b1f970509f752002',
 '.agents/skills/bmad-agent-dev/bmod.toml': '88dedc4ee90b88348dfceffde8cec6ae19dce16a486dfb172e92672c2a5de79e',
 '.agents/skills/bmad-agent-dev/customize.toml': 'a4ce77d837318df5be6bd17210af5c394ed5bb51bdf8e70923064051864cd66b',
 '.agents/skills/bmad-agent-dev/references/build.md': 'c35ef3d50c6ec9d2a0ca359c48f23f550638a4487f992fac3cedf7009bb8b03c',
 '.agents/skills/bmad-agent-dev/references/review.md': '5f79cf18a850e18a1eeedd63e1dc0dafdc8a59fa563474a8c04cf32b5accb63a',
 '.agents/skills/bmad-agent-dev/references/unattended.md': 'fa0446d79061ca15de345298326f744922e5e40f3da888a8c2298f4a873cc4c0',
 '.agents/skills/bmad-agent-dev/references/walkthrough.md': '3a4107fb88df45eafc8a5edcd344bf440e94559679e100b84d40f4f1ac5bdf78',
 '.agents/skills/bmad-agent-dev/workflow.md': '718b132142ac09a86fc9f11ce3bb42390167bf5a55e9498141e91f225896afca',
 '.agents/skills/bmad-agent-pm/SKILL.md': '15a55fc47385c8811a73e38a0ef86c69d2de3d1c861049d05eedd11ba2937819',
 '.agents/skills/bmad-agent-pm/bmod.toml': '4a3f684f2dd2fef934387f49271909517083c70afa50013b0e10e3bd090c886d',
 '.agents/skills/bmad-agent-pm/customize.toml': '6949206ec9bc45018a1e91b7e7d481628f1f2fbf3091209e2e2a83ea0d2ba66f',
 '.agents/skills/bmad-agent-pm/help/pm.md': '161d154ea6cd37b036367f421e0c44f0b6abde8b712a941e2220602eaedf8f67',
 '.agents/skills/bmad-agent-po/SKILL.md': '187f9606aa7b6443b6842edb73c5eab0284418ac94d7256761ec7804553b4c4b',
 '.agents/skills/bmad-agent-po/assets/bug-template.md': '9777d480569ceb99422c5d17e33c70e688d26a0001c1f5bd834a277f874ae6bf',
 '.agents/skills/bmad-agent-po/assets/epic-template.md': 'be99520b35455f3778729671217a95e1b5b494f853c051d6b5a561ea8ae29c08',
 '.agents/skills/bmad-agent-po/assets/initiative-template.md': '2aa7f27a732232843b01e0f7bc4a13fed8f63ab3162f178c86e20032c6124f4c',
 '.agents/skills/bmad-agent-po/assets/spike-template.md': '82d7aad820d6d5c2bf20177305db656ae24b3151adb70363de77d4cdba4fc494',
 '.agents/skills/bmad-agent-po/assets/story-template.md': 'fa676273b8585acda151fbd6597ca3091230db1531b7b1ebe8a249a425e9e285',
 '.agents/skills/bmad-agent-po/assets/ticket-template.md': '85e82fe08775ada71893b60c754e5461992b6bbdaa1db48b77cbf4df28f269c7',
 '.agents/skills/bmad-agent-po/assets/tickets-template.toml': 'f3a99ba797e9c498a92999704edd182e65e7df16bbafaff4e8f24a614976e6c3',
 '.agents/skills/bmad-agent-po/bmod.toml': '30ad6fa56fef7f73badf7d466e6b085b3f99ad64d3a44dab73111152ecd26d64',
 '.agents/skills/bmad-agent-po/config/github-ticketing.toml': '09d2ee6793686544652786de54d9540675f5df75aeeaed51d748831d5fc70428',
 '.agents/skills/bmad-agent-po/config/jira-ticketing.toml': '1c35064a74e62a11586f6a892b7416abafc37d2bd9f519302c7cc68d9979367c',
 '.agents/skills/bmad-agent-po/config/linear-ticketing.toml': '972f6ed9210ca6b16f554fd3559e65ee4219cffc2545edb86926bcbf5b47fd65',
 '.agents/skills/bmad-agent-po/config/notion-ticketing.toml': '43673bfaf82835c5faa555e9170f532b704ef960de78d5ca3161ea9a7e40b154',
 '.agents/skills/bmad-agent-po/config/repo-ticketing.toml': '967aa1ebc7276c32d45a947e05b1529d3039e32ccbe360a221265a5295f4fc76',
 '.agents/skills/bmad-agent-po/config/trello-ticketing.toml': '30768cb53bcc511d6dde7cb16efc0c1d455b13651bc659f870b047403f981f49',
 '.agents/skills/bmad-agent-po/customize.toml': '8af9d7302365d9a71e2ff29abab2751f6ef85e540f401a4da9f254f3be5741a0',
 '.agents/skills/bmad-agent-po/references/board.md': 'b62db0e0c40ba70d3aef5d5d1fe7a03e725c9d5d9f4c78a3798a8edc386bc54a',
 '.agents/skills/bmad-agent-po/references/replan.md': 'ff1b2e4c6f7920345d0789a0605d379dadd0bf3ae74b03f4b27056d1aa48da55',
 '.agents/skills/bmad-agent-po/references/slice.md': '4f5113d9b78955829464d86ba217546ca44c1f00bbf2b1a59c8abf9233e154b4',
 '.agents/skills/bmad-agent-po/references/spec.md': '0342ca8148976b047443423aa3f7ff308cf928572288f5114ba19319e080aeda',
 '.agents/skills/bmad-agent-po/references/store-setup.md': 'dd80c510dd9cbed6f50002b61bf71f2c1165823533860749dbbd6b75fb445890',
 '.agents/skills/bmad-agent-po/references/ticket.md': 'd535f4ebde32970ee0b038b1e949fc83458f52c4affdf2fb7627bde4e366c27d',
 '.agents/skills/bmad-agent-po/references/validate-checks.md': 'ce6ec33dde5be465c9ee2374d688d5ff4b39cf53beb61a24486130581066714b',
 '.agents/skills/bmad-agent-po/references/validate.md': '6572ef07889d25351a3e8c97fbc66af4d8171b4e7ca710a02a2326ffd2efc5a6',
 '.agents/skills/bmad-agent-po/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
 '.agents/skills/bmad-agent-po/scripts/memlog.py': '6b3e0f485f72fafea2c0ed06b290a191b0a4aac748889ee2b4fd185410ff5f47',
 '.agents/skills/bmad-agent-po/scripts/read_store.py': '2312febcff3f5e1b1148484783b16e68917ac6f48a219ad3170e14d1cf61be58',
 '.agents/skills/bmad-agent-po/workflow.md': '11a26318947873b1fc630cbf0f59032b49c4508786963baa744c5e6074320c70',
 '.agents/skills/bmad-agent-ux-designer/SKILL.md': '13c47cd222881a05fa8be21593ca95f561ef78270e09140df05f497eb7f2ba4a',
 '.agents/skills/bmad-agent-ux-designer/assets/color-themes.md': '1b8f80673f24e2c373fb2863c798429318487d406004e6457e25e4d9b636eca2',
 '.agents/skills/bmad-agent-ux-designer/assets/design-directions.md': '812f5b4198d8b146aaa98c8c3df6814875e7ecd641e8b4faa054d9da89f44914',
 '.agents/skills/bmad-agent-ux-designer/assets/design-example-editorial.md': 'ed10853ff4e43d044423fbaf5b24741db714354c3b314a5e0dc7163d556d4ff3',
 '.agents/skills/bmad-agent-ux-designer/assets/design-example-mobile.md': 'bae5ddfe11c4b55c3134cbd567d4fc810fea389475eb3605fedd96124fe33b13',
 '.agents/skills/bmad-agent-ux-designer/assets/design-example-shadcn.md': 'ba189df9538b87b6fc7023be22e734c86ba97178de52e2b37a9527a9c82ebfcc',
 '.agents/skills/bmad-agent-ux-designer/assets/excalidraw-wireframe.md': 'e59663e39d4ece59ef1009ed332889be535317f5ea2f51b382747f61cdba4ca0',
 '.agents/skills/bmad-agent-ux-designer/assets/experience-example-mobile.md': 'bb982b1d1a14b13e72fb50d3029217a520f7f5414d1dd5fabe839614f3dcc474',
 '.agents/skills/bmad-agent-ux-designer/assets/experience-example-shadcn.md': '5db6325799c098b99f418009053641efe253ed0925992ea2b1f33dd5f14f99f6',
 '.agents/skills/bmad-agent-ux-designer/assets/key-screens.md': 'ac279ad18588911f60d8bff281e07effc1f59ea21ac97befce95d6466fe24c84',
 '.agents/skills/bmad-agent-ux-designer/bmod.toml': 'cd0d1c51e5a56c8267b930223fb30ec95b95e755b2fa325b401d8986856ba1a3',
 '.agents/skills/bmad-agent-ux-designer/customize.toml': 'c0994f45149c9bf9540db1a35cf8fe341e7094be5d283f1fe8b2bfd564bee835',
 '.agents/skills/bmad-agent-ux-designer/help/ux-designer.md': '695342a58540ace1afad6d1ef0ae4b2810c14f01ea4cb656e65168c932826518',
 '.agents/skills/bmad-agent-ux-designer/references/creative-tools.md': '2835c1f628d691bd00510b077565441302981dc6b40139030bd112d090f310ec',
 '.agents/skills/bmad-agent-ux-designer/references/design-md-spec.md': '3d6d640fea03e05c47e57da211d982b25545b03f16ebe559892d274a3365d683',
 '.agents/skills/bmad-agent-ux-designer/references/external-design-tools.md': '76292ed514ad1109fd629519aa011cbea5e77cf497b1af795981fcf836947a0d',
 '.agents/skills/bmad-brainstorming/SKILL.md': 'f9dc4aad323a9c67b0cd46b9813a152e7e1e671cf8d82f7b6ba11ae45a6a7369',
 '.agents/skills/bmad-brainstorming/assets/brain-icons.json': '8db86ceac6b7056f2bccd896e96b90118bafc6a2ff4b65f1f924bf7a880c056a',
 '.agents/skills/bmad-brainstorming/assets/brain-methods.csv': 'fff112eabca1a9cb8b190f8314bc47678becc5782a2372e11c83daa0e33b6dfd',
 '.agents/skills/bmad-brainstorming/assets/brain-selector.html': 'c8bb63bb645d6235ade3e56d0e929654e06ab63e53df91b8092ff602d8ea25e3',
 '.agents/skills/bmad-brainstorming/bmod.toml': 'd8f72e3cdb91553bfde99d48073ccd1ddac2ca4c380b4c19daf7e2c96fdbf1bc',
 '.agents/skills/bmad-brainstorming/customize.toml': 'd931397226f99304ebece8a02b5f5bcea0e98f2be9be1ed4d675f38a6e007368',
 '.agents/skills/bmad-brainstorming/references/converge.md': '9316e20f2aceea9e56a86fbc7b2178048a036deacbd25aeba664e99e30aca897',
 '.agents/skills/bmad-brainstorming/references/finalize.md': 'f463a9022bded9a99bc5bf7a6a07a61d349c2b4c3e635db2e726d7b66bfc0897',
 '.agents/skills/bmad-brainstorming/references/headless.md': 'd649e210db8c7a0bdbd42735b947bc5059c50bfed42dfc5b51abcc6210711ac2',
 '.agents/skills/bmad-brainstorming/references/in-chat-techniques.md': '540485fe300024e22e36dc08b1b71b6116ead28c31b79dc38d2552a18e23757e',
 '.agents/skills/bmad-brainstorming/references/mode-autonomous.md': '80ec2843e6c2090f65994af2c36c59df6d15ca12a34377e7e27d9b1c9fe48039',
 '.agents/skills/bmad-brainstorming/references/mode-facilitator.md': 'c18b0ce5a5a3865ff10083d900c1670cb03e6a2303afd0bdd59b66a2c349202a',
 '.agents/skills/bmad-brainstorming/references/mode-partner.md': '08fa5aa0efb5dd65a5b72aa8800dcc77f52e00e3abb96b6c81355b02e8303b45',
 '.agents/skills/bmad-brainstorming/references/resume.md': '74911c10e185f165c4839bfb7da123d83b62e4aacac753d0ad305d3dc110ff9d',
 '.agents/skills/bmad-brainstorming/scripts/brain.py': 'bca80f0ba49f7fff1de17d3ffea9bc4784fa9a778c2e2bdffbbe233218bef066',
 '.agents/skills/bmad-brainstorming/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
 '.agents/skills/bmad-brainstorming/scripts/ideas.py': '2ed00926c8e47be2eb76ea39f211a5d6507a433a2d66f18540a39a04875b213c',
 '.agents/skills/bmad-build-auto/SKILL.md': 'cab3cc8a54e8cc55e4d012f1e4198dfeef78c18eae8455bf9d6e34a6969d63d6',
 '.agents/skills/bmad-build-auto/bmod.toml': '2b096c39da10f6f0abb2e898990cb3e9f7eaf6abf867fa8588da309ae2cae65c',
 '.agents/skills/bmad-build-auto/customize.toml': '315bdd8b9e9b87f0a5564e641a969f6a24be8cd2f49b8a3da8c8c6b45836b94c',
 '.agents/skills/bmad-build-auto/help/unattended-builds.md': 'f0e28b3e56d991984befed01343445146207c95cd29764f410f1c2d6214aaace',
 '.agents/skills/bmad-build-auto/plan-template.md': '6e0c355843a9ff163040328e7aaf816ae8fb6e9e1590dbce1db13597012062ac',
 '.agents/skills/bmad-build-auto/references/claims-check.md': '25fb9420cad1d453d12d2a6d7eb97142fed97204513a1a9cab4ca36756e2d67d',
 '.agents/skills/bmad-build-auto/references/deletion-check.md': '2690305265a71a83c46f3f35f2c972552d440447d9fc3e5ac20b5f728cd7749b',
 '.agents/skills/bmad-build-auto/review-prompts/edge-case-hunter.md': '139eb942f8dde0c6cc3d9e5b6e1674596ac5deec45e698ea567e58fcd00c0dcc',
 '.agents/skills/bmad-build-auto/review-prompts/verification-gap.md': 'a638221f32731a60670c56cf95488062eb222c298826dd54a0fefd081e87a96f',
 '.agents/skills/bmad-build-auto/step-01-clarify-and-route.md': '3e49b0aad565c04531c18eb4a20a49316f5c930d7ed42f8a9a32a2d2dba45556',
 '.agents/skills/bmad-build-auto/step-02-plan.md': 'cf3510f4e8c3b01b9d8a511d77fe39769db6e9163f7baf93b161fcc9eb3cee56',
 '.agents/skills/bmad-build-auto/step-03-implement.md': '2017bc86c395fd044554e68cd50bf237a24d99b71d8098a5647697046b140deb',
 '.agents/skills/bmad-build-auto/step-04-review.md': '4b3ac9a65d042152b183c04ce0521d78691d7255b8bc7c8cbdc3a8ced2994a71',
 '.agents/skills/bmad-build-auto/workflow.md': '6d958740af03bb95f5d88f41d33850e4b280d4b73ccebbfd444a91dd2b556763',
 '.agents/skills/bmad-build/SKILL.md': 'c0b221c93536e1ba45de134e60a794db0ca7db138a2a26a020fc570f32de7df3',
 '.agents/skills/bmad-build/bmod.toml': '3dde9f5acc3c20dbf080d3832cd3a14491221fb8287c5558a67f74d9f29d2096',
 '.agents/skills/bmad-build/customize.toml': '824ea02c3582b2298bcd76debf271438a25b302e63731d907f320ea15bd22825',
 '.agents/skills/bmad-build/plan-template.md': '50dfa171ca862b2b5a24b4bae721dcee60a168791c713fac8d3236dda49a07fb',
 '.agents/skills/bmad-build/references/claims-check.md': '25fb9420cad1d453d12d2a6d7eb97142fed97204513a1a9cab4ca36756e2d67d',
 '.agents/skills/bmad-build/references/deletion-check.md': '2690305265a71a83c46f3f35f2c972552d440447d9fc3e5ac20b5f728cd7749b',
 '.agents/skills/bmad-build/review-prompts/edge-case-hunter.md': '139eb942f8dde0c6cc3d9e5b6e1674596ac5deec45e698ea567e58fcd00c0dcc',
 '.agents/skills/bmad-build/review-prompts/verification-gap.md': 'a638221f32731a60670c56cf95488062eb222c298826dd54a0fefd081e87a96f',
 '.agents/skills/bmad-build/step-01-clarify-and-route.md': '076f2f6d5b286d4aa1cc00d3fc3c0991ad23761c2da12b5af7fb44c1bad25ad8',
 '.agents/skills/bmad-build/step-02-plan.md': 'a4ef65ea13668462927703000e5786c3ff606ed08865f7bd2bb31c83e06ead92',
 '.agents/skills/bmad-build/step-03-implement.md': 'e492fa9df4ee93b777d51bb621699d4fa8e34b9b17ac989459c59d65e7388a22',
 '.agents/skills/bmad-build/step-04-review.md': '1b152f3f957a964f9965b33327afdfba19bc1994ed65ebbd1ffb032dfbf3453b',
 '.agents/skills/bmad-build/step-05-present.md': '7880f7203794ffae4ad703ba6110a3347c20d31e1f47f0da188770e2c4738a27',
 '.agents/skills/bmad-build/step-oneshot.md': 'e5224b59395175bb6219f8555e85ea01f6417ce3597bf2284f916ac27914a205',
 '.agents/skills/bmad-build/workflow.md': 'dc1fa43c4d3353fd6f3c237f56b95301f916bacc801e01b87d049e8c3831d852',
 '.agents/skills/bmad-code-review/SKILL.md': '23bd02f03743ad81da5326fece346b371580abf8114e9c5f377d226b8ffde1bd',
 '.agents/skills/bmad-code-review/bmod.toml': 'f5891d406876e4dd9681408f7d304f8d75e739a0fee646ef9cafdf862b73e71f',
 '.agents/skills/bmad-code-review/customize.toml': '075bad274929383c18034d7f6c6713e6ad61b7284d03cb98e1c8cf8f6b82f727',
 '.agents/skills/bmad-code-review/references/claims-check.md': 'e7a26d72f810d7cc9796047574632f1a51d83118e2b112004e9fc8907145ff83',
 '.agents/skills/bmad-code-review/references/deletion-check.md': '2690305265a71a83c46f3f35f2c972552d440447d9fc3e5ac20b5f728cd7749b',
 '.agents/skills/bmad-code-review/review-prompts/edge-case-hunter.md': '18b23f2c4f7adc537f43156d8a03c002f86113d3f95c4a5d3dbbfa7e6766ff50',
 '.agents/skills/bmad-code-review/review-prompts/verification-gap.md': 'a638221f32731a60670c56cf95488062eb222c298826dd54a0fefd081e87a96f',
 '.agents/skills/bmad-code-review/step-01-gather-context.md': '9af810073f7a969eeda593dabf353986805636d5340acb5844331fd315ad3eaa',
 '.agents/skills/bmad-code-review/step-02-review.md': '78a3faf2ec9daea7e1c268bedd95436595496ff0dc63bf9968d059deab98dc3c',
 '.agents/skills/bmad-code-review/step-03-triage.md': 'b89c1a1a7f2a445a556d05a73e939625638dfbdae98f6ab72038fabf81998171',
 '.agents/skills/bmad-code-review/step-04-route.md': '58d348763fb29edd83a34f55b02a378e9a14873f897ee85373f8c1c4f9ec8ebd',
 '.agents/skills/bmad-code-review/step-05-present.md': '1879e10653e5a4d20af0152d3d2ec4dfffd4454571be897d2f19e6eb520de165',
 '.agents/skills/bmad-code-review/workflow.md': '837472401b7354b26eb5506121e2823322ff62b08416529259432208e796b760',
 '.agents/skills/bmad-customize/SKILL.md': '240d536d5f84f9be628ebb36b7b3e23ae03603d9da0d5cbc3c4658509fac6c43',
 '.agents/skills/bmad-customize/bmod.toml': '24f44ff34f66846897e45591d1fbfb34e3aa6dbf4196aa4ea978c7e241dedc58',
 '.agents/skills/bmad-customize/help/customization.md': '150970a6195a76e5e7c262991df5525676d6000922632857502cb42200110c86',
 '.agents/skills/bmad-customize/references/central-and-rules.md': 'a6732ea16f64ebca511475e687974c7d5f07fbce5de48483d7b139ce54d5702f',
 '.agents/skills/bmad-customize/references/document-templates.md': 'cb93631b5d1172be9e30f3af982649f309f1b32a5686702329a09d983665ba66',
 '.agents/skills/bmad-customize/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
 '.agents/skills/bmad-customize/scripts/list_customizable_skills.py': '991a2b169c4e47bf6bf084a02021b14d31ef77d7c99c86146c6194dd388e4814',
 '.agents/skills/bmad-deep-recon/SKILL.md': 'd617c7f2d85b0cb0d5bb41deba5f2e894459ec2718f4cf009c842962be1ee2bb',
 '.agents/skills/bmad-deep-recon/assets/codebase.template.md': 'b731cfc0e2d70c32b5686e7cab3322cc820de4c37884e65ac3aba20f9709c433',
 '.agents/skills/bmad-deep-recon/assets/research.template.md': 'e70f1881dd4e0f8606c74180ef824142b7c98f94c0581f9ce925772a529c2aa8',
 '.agents/skills/bmad-deep-recon/bmod.toml': 'ada4064af32314f9520b9b8b61c9fbd9a6a09982f5d7c566e209ff092673645d',
 '.agents/skills/bmad-deep-recon/customize.toml': '8c8020b41c6d230e639148d1bd55a8554f8abc96f7ceb77cb4595d4620821c87',
 '.agents/skills/bmad-deep-recon/help/research.md': '236e8dd98cc7dda6a78d7910b5be7fa06febde563d6180f3365bc0c05d247d34',
 '.agents/skills/bmad-deep-recon/references/codebase-analyzer.md': '8bffe26e92ea22eb9ce615f97ac2059fde6d92e7053c66f2ab7592ec42d6ab9b',
 '.agents/skills/bmad-deep-recon/references/codebase-historian.md': 'd7bb7b94d88353b6e9a3e7e48b7684fb4d8925cd80100fdbaa2a9cdc9a3b6493',
 '.agents/skills/bmad-deep-recon/references/codebase-locator.md': 'd13f460af2bac97e5142aedcd3fd0e39b1e52e20ffe5b01df1e60407ffc5c66b',
 '.agents/skills/bmad-deep-recon/references/codebase-verifier.md': '67b9b8aac2132c9ee9a6c744d7dc77acdb5df844dc7a2026b22926d87920a94e',
 '.agents/skills/bmad-deep-recon/references/codebase.md': '9d3f07da083eec5b54a4356c9974007dbfef68b1552b8dcd28e2bb7f70a5db83',
 '.agents/skills/bmad-deep-recon/references/draft.md': 'fef2f65ae96cfa0fbb735dc663adebf2f1193a8080059c47c75d00d6888fb2bd',
 '.agents/skills/bmad-deep-recon/references/finalize.md': 'd29584a8efe4031bba6a5db4494f9682f07c0712d1101d796f2213d180a70ad0',
 '.agents/skills/bmad-deep-recon/references/html-briefing.md': '3b2aed1f29d725d40f65c0231faafc70ba576e17acb10df0ccfd95952a63af65',
 '.agents/skills/bmad-deep-recon/references/lifecycle.md': 'd3ddfdc1d4a0270e5a85d85c7b0466fd19ef72c4867169b0415a5e70357c4065',
 '.agents/skills/bmad-deep-recon/references/process.md': '43775d2a11f7380bbae401b9853d84144aaf2bfc7f437835fe38f9081a1f0ae2',
 '.agents/skills/bmad-deep-recon/references/run.md': '88d5c807a37d979cd469e668f8407f1db061443a1e3c31a8f93d3385bb1cfe44',
 '.agents/skills/bmad-deep-recon/references/selection.md': 'da7fbd157e11e86eff3363639feaabfe3e4257e5381e8a4464df848ec9a95ae0',
 '.agents/skills/bmad-deep-recon/references/synthesis.md': '5ff19f5b5e8555b736c62fae9ab71b8735480bfab9fdd2ff1bac21f0170cd5e4',
 '.agents/skills/bmad-deep-recon/references/verification.md': '08559d3b917326ef35e5c97b9e4fc0ea1bfa4ec2f2f4e1c79e8dda0b26721929',
 '.agents/skills/bmad-deep-recon/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
 '.agents/skills/bmad-deep-recon/scripts/recon_kit.py': 'de3b2a1923e85dea0e49fed22c1f5255a17870c1ba0b49cf257a9a41fcd6f329',
 '.agents/skills/bmad-deep-recon/types/academic-lit.md': '50a9b43b76eeb3ebc61b8586840227294723f605b0ee3f705b7d520228144834',
 '.agents/skills/bmad-deep-recon/types/competitive.md': '519749aea0145ef47a6312d44957ee29c7945c2433a54db108d8af62419293a9',
 '.agents/skills/bmad-deep-recon/types/domain.md': 'ffc3a8e2254a2f87d34dee5f5df65e3933a8ebe8923bd33ecf5a8b4dd358ae2f',
 '.agents/skills/bmad-deep-recon/types/market.md': 'd19f819b4e31e5ec947656666e2af91f6d1ab34d30c0ec19594a7c2928c6bf1e',
 '.agents/skills/bmad-deep-recon/types/technical.md': '75cc8040ef5d6dda816b734b024606e49a09805807c3c238f0e41bbdb71fb6e6',
 '.agents/skills/bmad-deep-recon/types/user-voice.md': 'ecc64e97faa398d6b4a0baddb0b37c8734023d35a59f993ac0d80ab2143a6742',
 '.agents/skills/bmad-facilitate/SKILL.md': 'e3ac6fadf1ce49a965b5dd2974557c0b5d389f25e8420748448e54df7ecde6f1',
 '.agents/skills/bmad-facilitate/assets/rubric-document-template.md': '154ea092b283eb3779bfa90079e41f647d7a4ba56a909b1080cd19ac6fb2285d',
 '.agents/skills/bmad-facilitate/assets/template-document-template.md': '4a895a5679fbfd69240c048ee3be0751a3cfeca6c75774c16ac689ce22de271b',
 '.agents/skills/bmad-facilitate/bmod.toml': 'ebb8de2382d5a600cb09b68ed8aef524212970bc87d136fb07ad14239a2b9928',
 '.agents/skills/bmad-facilitate/customize.toml': '69eff484fcf222e675f57d60369dc9b88fa4ce13aafc5c4484919e6596be404d',
 '.agents/skills/bmad-facilitate/help/facilitate.md': 'b5b588d180613cc986144665081c701cd91d428361f41994d3b75825c5013ac9',
 '.agents/skills/bmad-facilitate/references/finalize.md': 'b2863aad3692182b73a7dc939d86aa7f44f526f88c9d723180979fd48a602788',
 '.agents/skills/bmad-facilitate/references/headless.md': '28b2c1ce9a672c725ef29ce490fbf1b6334f536c118794e9f9fbe8b97b8a6e8a',
 '.agents/skills/bmad-facilitate/references/rubric-general.md': '6d62f83e7e9114af42fccb278115e7e8406569ebd4e4726ed4f53bc370dbcba6',
 '.agents/skills/bmad-facilitate/references/update-validate.md': '7c1d1f17029845fd4312194ad7e32112034fe8a37961797aac07b94c4e11191a',
 '.agents/skills/bmad-facilitate/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
 '.agents/skills/bmad-facilitate/scripts/progress.py': '98221a916cad48bcb4dea2e9d873040b8de4e34e07a03842dc9f02045b485bee',
 '.agents/skills/bmad-forge-idea/SKILL.md': '707d0a1853dcaa0469f759c118a60e36bf9b6f2c265e7a37409cc28608f9ae5b',
 '.agents/skills/bmad-forge-idea/bmod.toml': 'f68fe338aac647f989a5db8ee4d4ddc487846ffb482db38b2a4fe65e60a37710',
 '.agents/skills/bmad-forge-idea/customize.toml': '622facc6c47fa6eaec537b15c304992605cb0f41b0dbb18645722131b805be56',
 '.agents/skills/bmad-forge-idea/scripts/resolve_personas.py': '07e4ef124c0a63158090dee1ecd010e8e24fb158a5815749563dad19982cbebb',
 '.agents/skills/bmad-ingest/SKILL.md': '38252e83a56b81210c203a42e6aceeddc5cf4776e08034dd3c8e4390a9168f7c',
 '.agents/skills/bmad-ingest/bmod.toml': 'bbb5da8d86178b0c879927502eafabb6a04203e700afafcd3008c4f6df8277d1',
 '.agents/skills/bmad-ingest/customize.toml': '8ec1b2b436b6246ca43a0aad8705265905fc36b60b4770487411be338b89f8ff',
 '.agents/skills/bmad-ingest/help/ingest.md': '2c440880d7e9256b3c015b20f35a8835c3811e32edbcaceced21fb929033acd2',
 '.agents/skills/bmad-party-mode/SKILL.md': 'b3744ad9a3aece716f8a15e186b65d516077aa8c74f77e3af3701e11cc3dc9cc',
 '.agents/skills/bmad-party-mode/bmod.toml': '81f678fbaad85d2de56ed1a7acfabbf569dad86185089031e58a0475d18422ab',
 '.agents/skills/bmad-party-mode/customize.toml': 'f9796691ce03d1108394da824fdacc6b148cf48fed2cdeaa2f9bc5f266df1ef5',
 '.agents/skills/bmad-party-mode/help/party-mode.md': '0491d0637f6d23c94b4c79055cc04663cc560af34ebd1bd8021b2ba6f65675df',
 '.agents/skills/bmad-party-mode/references/create-party.md': '8f4ae6f618bc885b8ef0c27e3b3e5e92001ea3a9742b1ce4f71f807ad2abe16d',
 '.agents/skills/bmad-party-mode/references/mode-agent-team.md': '586f9489a7a9ae83e3dd4b7928afcd25195b07ab51364173504494ec1bd0063d',
 '.agents/skills/bmad-party-mode/references/mode-subagent.md': '8d6b2fa61657f348898d51da51c74f92ce5eb38652edd5dc5a2ce67b34d1fb8a',
 '.agents/skills/bmad-party-mode/references/party-memory.md': '02063394bfb3f1d8a7a43e77262d109b87eaa86530e6487e87db11f6871d0869',
 '.agents/skills/bmad-party-mode/scripts/party_memory.py': '44679148e25fa47b072855ee1dbd1327b25f5862a55589a7798a0881d9f451fd',
 '.agents/skills/bmad-party-mode/scripts/resolve_party.py': '46ec2ef67b63441d7c76e4e453f8b569ff4eac4751aef55622a910707a3cc10f',
 '.agents/skills/bmad-project-context/SKILL.md': 'a1d426ccfdc6a589d511f16ebb95bcd0e85172cae86a8d6137cf0cd53dd18960',
 '.agents/skills/bmad-project-context/bmod.toml': '67f1bcfce0b4db0341775e031d4b1a6ccbafc1cdc71e6fd2ec235cde2958d377',
 '.agents/skills/bmad-project-context/customize.toml': 'e3f65326f45b189e72f5a3f4722aaf60655aeafe78a7aeabe5908d02348b8eec',
 '.agents/skills/bmad-project-context/help/project-context.md': '0f9b72d57bfc41713482a8257fe6906ce954295b692f93c82d12ca38bdba1233',
 '.agents/skills/bmad-project-context/references/best-practices.md': 'cc98e9a4f21a70e15c9170a2caa2e1d4da3be1c84ab7f827cd43df001e36b512',
 '.agents/skills/bmad-project-context/references/template.md': 'e1554c4109f012ff3dcf92f72441bc831b4f0253bd7d77274946965952e731c3',
 '.agents/skills/bmad-qa-generate-e2e-tests/SKILL.md': '7ffa87548242079270acf0ccdd978aafd2930e70bf7e23ede3720a4ed1334109',
 '.agents/skills/bmad-qa-generate-e2e-tests/bmod.toml': '86579730403b2698a2ce2f9f9db94219df6004c2d8fbd992efc0cc2ed9d40112',
 '.agents/skills/bmad-qa-generate-e2e-tests/customize.toml': '66b768b4f5bc6eee5b0fc54b5ffd17fbb2a95e70a9385c48eb76caa1456acb1e',
 '.agents/skills/bmad-qa-generate-e2e-tests/workflow.md': 'f8e4306f9a8ee19a97ef5d501b970de334f87422f7046fc417cd633640200a8d',
 '.agents/skills/bmad-retrospective/SKILL.md': '5ad3e706d1f243302cd809e78b9f440cea3e4e158b7fdf4a5af79ce1cc703ec2',
 '.agents/skills/bmad-retrospective/bmod.toml': '72ddc659c8d5faa5f4cefbc002985f79b6ff4cebfbe918e6cdd1630885d2fb7d',
 '.agents/skills/bmad-retrospective/customize.toml': 'fb04fb143dc57ccee0657346724f6af6d66e860aa3dafa22c0064f5a77ba04c2',
 '.agents/skills/bmad-retrospective/references/acceptance-verdict.md': 'e0b2e8d93c7c163aa7d205109143fb66eede09f806b80ce938a238714ad720e9',
 '.agents/skills/bmad-retrospective/references/aggregate-views.md': 'bd7d826b271f867d1dac7e3181495649735b57a7e542093ab6b744e61b82af58',
 '.agents/skills/bmad-retrospective/references/evidence-gathering.md': '76747ffe5cc3408da055cb87a2006de14b6bb3c619c713176c4a5b6cac5c6882',
 '.agents/skills/bmad-retrospective/references/retro-document.md': 'f16aaf5b164e4afd8fdbf42091d291711bdb50240e2a52007cd4953198510412',
 '.agents/skills/bmad-retrospective/references/team-discussion.md': '9c744f4eca8774df39bf4a6a7b94573914ea458ad0decc01414ddaad49146cfa',
 '.agents/skills/bmad-retrospective/scripts/git_evidence.py': 'b1c7ceb936ede23b9606bfee06aead8bf7185da8945e2ee192ece46d50121522',
 '.agents/skills/bmad-retrospective/workflow.md': '397d0eb97c80599b380dae8e2e4d4253310b8eab8a3179ae4802764b2d3a0f77',
 '.agents/skills/bmad-review/SKILL.md': '86db5554acf07ac4006de4f2b20bf0d563e9327b6494484ecdff7bfb974e74cd',
 '.agents/skills/bmad-review/bmod.toml': '3fb25f721d22e7fb863b0ebf5a86e45549c0cf705c0eaf7d0c37f017f0144bc3',
 '.agents/skills/bmad-review/customize.toml': 'd2b68d0d516ba614885963f5817d748d5b09eac9d2e8f0b08e56ecca2b8adaa9',
 '.agents/skills/bmad-review/references/editorial-common.md': '59dd86b02df64b714c7d174f471a99a6986b217008e7577fa363f6c1440a84c9',
 '.agents/skills/bmad-review/references/lens-adversarial.md': 'f04181ba5958d3b52acd49d0f762085e887e72722857346b192ff1f275a03a06',
 '.agents/skills/bmad-review/references/lens-edge-case-hunter.md': '615135ca2c388cba8e546c006c1a19198471267f8a7cb9cad5eb7cc5d688c2a3',
 '.agents/skills/bmad-review/references/lens-prose.md': '5d54b690479664f83cf322067fc850bc0a54c7ba75f92d302075044516b8ba36',
 '.agents/skills/bmad-review/references/lens-structure.md': '5a6a0a2f53a1dfde909fa5965873f67baa30f79c6e63bf4216b4a61021734078',
 '.agents/skills/bmad-review/references/lens-verification-gap.md': 'd8ee4cbb18b8f2aad012caa533f21ba2f3491f34381e9b21470b1e09874d012a',
 '.agents/skills/bmad-review/references/structure-models.md': 'd2b1cdc902d13c21d9fc6670f272bbf4add0bc00346d599e87e7e2f435c3ddac',
 '.agents/skills/bmad-shard-pro/SKILL.md': 'cfe98707092b4040c969002e8857d77d8c7146098f9840c07c6b0214af9af86d',
 '.agents/skills/bmad-shard-pro/assets/sharded-note.md': 'b986f128c031b17f2f28620d128c137502f30c0fbefd5766147f9c0c49495420',
 '.agents/skills/bmad-shard-pro/bmod.toml': '08f7f303e2af76da8a0e2b92c89ec51551204e3d660af0d2e30013c293725f8d',
 '.agents/skills/bmad-shard-pro/help/shard-pro.md': '12e7cb873bd5bd79dd4129e69406f71f4494278283594cd7a1a6014e7735cd30',
 '.agents/skills/bmad-shard-pro/references/update.md': '39a2b705569f4d79b93d599be84080e26cc4d57dc22f732b758631329e07422c',
 '.agents/skills/bmad-shard-pro/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
 '.agents/skills/bmad-shard-pro/scripts/shard_tool.py': '5cf87f8f0150949ff4330372671bf229e2904fcc263a2ad3e41dc5bfb7ef51af',
 '.agents/skills/bmad-walkthrough/SKILL.md': '15a002f975441bbd57ce6f6dd458729955ebb9c2bd603b74954919690557e1e2',
 '.agents/skills/bmad-walkthrough/bmod.toml': '8a80e4bd73d51acf2724a56f248dfd097aea056e3a157aa0808540a74b02034e',
 '.agents/skills/bmad-walkthrough/customize.toml': '303ed2eb857f07adcd59328916f5402cd32b0b39a201c90dd92090da1587ea9b',
 '.agents/skills/bmad-walkthrough/step-01-orientation.md': 'dbc29d319e8981815a3515e6afa0dd12e72949996d75979b86d26bbebb5c111b',
 '.agents/skills/bmad-walkthrough/step-02-narrative.md': 'ee601c9a034c48e18269678cda5aeee1d669bd878bba3ff820e5fbf762f5940d',
 '.agents/skills/bmad-walkthrough/step-03-walkthrough.md': '81202306ae40b04944278355c59cb15ea077df0bd5f1848e2f95c450ef7232a1',
 '.agents/skills/bmad-walkthrough/templates/log-template.md': 'd7b7aa7cbea9e02202b8c8fd5d7f0bed7223df1fd65bf1a2327ed39e784b02b0',
 '.agents/skills/bmad-walkthrough/workflow.md': 'ce7ea4fdf6cb3bc4345518be62ea2f20ab2919552c57c4275c95d5178ec06e6f',
 '.agents/skills/bmad/SKILL.md': '87e6fc3434193aa91c9a245ba8f41fded10bd540b3c7bf169478211effb69165',
 '.agents/skills/bmad/assets/config.template.toml': '10118c70f2bdf724734fb67aa4c0db9127affa3e8f48c38452d9d7756d5676a3',
 '.agents/skills/bmad/assets/model-catalog.toml': '5518c68145cc0ec0314495ad1e6ce2b0b15d344858ae1d25063474cabfaf824d',
 '.agents/skills/bmad/assets/modules.toml': '6327b94e976d5f2e42e6827c9ce5e2e5204adb03a526b958355c42ac95fab753',
 '.agents/skills/bmad/bmod.toml': 'd50c3a98fb1833f08faf31261ae1bae506aa1fc5383d043c7d8684545dc5a506',
 '.agents/skills/bmad/references/help.md': '54c4e5c153d09dcbc69aabeafce10bf6fa9025ef5b88372934180c3de7fe329f',
 '.agents/skills/bmad/references/initiative.md': '214b71394a689a0519c26c1ad10086ec34df1f3a22e8e960ff82d72df77ae7ab',
 '.agents/skills/bmad/references/migrate.md': '423e90111d159e8b4416c615eaeb1f50ca158a9d54a20d06758f335eb639013e',
 '.agents/skills/bmad/references/setup.md': 'f06566105352cb886232bee48096a6f511f72c9d6620d151f7c22c1bb92609e0',
 '.agents/skills/bmad/references/tutorial.md': 'e963b5ed2b982bbb5ecc0d9261cce9200c46e9b1a2f72195717586e7db9649f3',
 '.agents/skills/bmad/scripts/bmod_utils.py': 'dc9d53277fa3ad48626a75b3ce47eed67384d0c127da1fed0ff235187cd7ea0e',
 '.agents/skills/bmad/scripts/config_utils.py': 'b49145a92b17429db6f849d3570fcb4e916b781b076cd68671ca46f577e292bb',
 '.agents/skills/bmad/scripts/detect_env.py': '13fe4dc3aaaaa6559b67dc1a7796e18ed6e622abe2a98dd66347a2c882eb7edf',
 '.agents/skills/bmad/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
 '.agents/skills/bmad/scripts/knowledge.py': '5f727246a9d01e3c00318c94d37f013455b9be6af88635435007aad7c84e37df',
 '.agents/skills/bmad/scripts/list_templates.py': '5ad9164ed396fc8382a67ea3f86ea5d7737db5cfcd86a3dfe73692441899ff84',
 '.agents/skills/bmad/scripts/migrate_v6.py': '373e6b46cbf8d323f779d3ca964ddf60174e2da3b69aceb759533be2b1fe6634',
 '.agents/skills/bmad/scripts/modules.py': '466d5d8579b05cdc99e151ba984a4eb52ab11261b5319b945e30db2ad75e5438',
 '.agents/skills/bmad/scripts/render_skill.py': 'e9f598afb5284f217d3f4a69927d14f41e9f61235a6fffdfe28661e66adf0988',
 '.agents/skills/bmad/scripts/resolve_config.py': '52ddd2699d2777f3250bafddcb8eb1979b64ca2b23e908ccfe7fda31e5ca682f',
 '.agents/skills/bmad/scripts/resolve_customization.py': '272a16082e13e69fb63e78895c5459a7e0a5244809af8092cbf4a76000567a73',
 '.agents/skills/bmad/scripts/roster.py': '1694c771f564b248e2e7d981b53509f68529598f4bb0b2c21552a62aa6dc5e1f',
 '.agents/skills/bmad/scripts/setup.py': '696b3e7027c501be3ba37b864b0144728eb1ca78897123e30c5fff255021adb7',
 '.agents/skills/bmad/scripts/setup_check.py': '5e47a7255e7a478d335f0b41a130bf6adec2482f9f6662467ea478cb27530121',
 '.agents/skills/bmad/scripts/stamp_release.py': '18b6569e84ec32fda15cb8eba9aeb8e0da697e6d7f31f790898b09439724544f',
 '.agents/skills/bmad/scripts/startup_check.py': '24c642b5c3b9ac76339df392388e175f71fd8cb3b3ac00a2ee0068f1be50675e',
 '.agents/skills/bmad/scripts/validate_manifests.py': 'c1d649d226350017af0914b1da506b5d9c5df9a8c7608ae4fb93087dd24ac5b0',
 '.agents/skills/bmod-core-tools/SKILL.md': '152c613e91276fdd88affee8ca24912f8ca9fe16b5a2a8f62b260ed6f05d2eea',
 '.agents/skills/bmod-core-tools/bmod.toml': '9e038116a43bcc90a789b9315fc6e2ede21c7e77912ca4f4fc2a870fcaa494bd',
 '.agents/skills/bmod-core-tools/help/modules.md': 'f37b13106e512e8b85de092f425ec096c3cb8280259ff5ef6eaa7fdc910fe4ef',
 '.agents/skills/bmod-core-tools/help/routing.toml': '140ed3851c250d6851dffd72754f09c202642329eda7041e457a4e101baf4c6e',
 '.agents/skills/bmod-core-tools/help/team-adoption.md': '92878a5b0569d6f1bfe65359ac943e75dbcc0252cf0a1efcc2c9c7c72381a165',
 '.agents/skills/bmod-core-tools/ingest-templates/template-document.md': '74174f4937e9aec9aa910b50f4806493278b410697de8a585064cdb36ed45871',
 '.agents/skills/bmod-core-tools/ingest-templates/template-meeting.md': '55ed8cde3744f10368c1287d0a0b48c8bb9b0cbcdd208164cd09e06ea3d0b062',
 '.agents/skills/bmod-core-tools/ingest-templates/template-one-on-one.md': '614366cf5fdafbd546366633b1c37c69f63ca591c9da65fd03578df41b433ba4',
 '.agents/skills/bmod-core-tools/ingest-templates/template-thread.md': '4e9a90d343c7bddd4bfae9a7a8ef1f36f1ca4ddb8d271906437ea15a5a7431f1',
 '.agents/skills/bmod-core-tools/ingest-templates/template-voice-memo.md': '18f7ac7c5c724eac142febda725b97ad09c4a5be7b2a0bb180f83a11ae9c7f2a',
 '.agents/skills/bmod-core-tools/retired.toml': '67f15f4fa6782969fc7ec4b9ce91074330a88f580e5e5795bfb78b715cd60e70',
 '.agents/skills/bmod-method/SKILL.md': '8d242353f7f6b457442ccf1bd99efe88d66fe7c5882b372ad4122caa7279817d',
 '.agents/skills/bmod-method/bmod.toml': '7a136d7618aec0418a304ab4248911ef106e4bb899b389daf07e48cf99d7584d',
 '.agents/skills/bmod-method/doc-templates/guidance-method.md': '363510b76e76cc0c9e783708b8addab37d526333bf5156f83d9487d216650a5a',
 '.agents/skills/bmod-method/doc-templates/rubric-agent-readiness.md': '3cd5e42f79752ce0b3e564439fdc2af3aaf29bcd8dc2bfddc18add278e5db565',
 '.agents/skills/bmod-method/doc-templates/rubric-architecture.md': '10e30adee1cac6bbdba2c9e8cf598939d25067dd37fe7bca2145c6278514169a',
 '.agents/skills/bmod-method/doc-templates/rubric-planning.md': 'a4284a830ba4cf76677f127896130527e761c57811a52c09e1833955686d9ad8',
 '.agents/skills/bmod-method/doc-templates/rubric-prfaq.md': '00a5b02f86a8cb42a88bcd25bd94815743ab3ce1913eb7ad84ca9bf71e19ccb5',
 '.agents/skills/bmod-method/doc-templates/rubric-ux-audit.md': 'e4fe8441aa6e7b955dd755f476b246be1129dd226a158512dcb12b1f81185b4d',
 '.agents/skills/bmod-method/doc-templates/rubric-ux.md': 'fdae3cfb6cb6f8aa74f8fe10bca0696c134f41f64797360b6748d2e3655d5abd',
 '.agents/skills/bmod-method/doc-templates/template-agent-readiness.md': 'cde193563ea447328bfde40c858b0b96d85266ffa7bee01c83947ae0fccb0575',
 '.agents/skills/bmod-method/doc-templates/template-api-design.md': '23969084bb137ae47042895ca66644c1290da6b94c3bf5e602d872010d66a6d9',
 '.agents/skills/bmod-method/doc-templates/template-arch-enterprise.md': '58eafa143bbdd9220297e2e31609685d73ce1f64e22200f00bc6e5072b2cf535',
 '.agents/skills/bmod-method/doc-templates/template-arch-epic.md': 'e91b1075021c15fe4f52940c0cc16d5e65124c8b3606a7e8323c574b8981ae97',
 '.agents/skills/bmod-method/doc-templates/template-arch-spine.md': '887a76ff4b1d0f23623cfd73bcd8f895272ef486224646aa83b41be92416a952',
 '.agents/skills/bmod-method/doc-templates/template-brand-identity.md': 'efe5a509e6534f9286807b3bf160b9021a493c40ab0ff9f55969bee59bf2c55f',
 '.agents/skills/bmod-method/doc-templates/template-brd.md': 'a509dbbb47f0fd6faf9a6d7298c33f9ddf5f92d40dc5e6df0b38b2e806c7050e',
 '.agents/skills/bmod-method/doc-templates/template-brief.md': '7a5fd4c91cf094780183e63154dada99819a45c896652c501a12562ab7d56ab3',
 '.agents/skills/bmod-method/doc-templates/template-business-case.md': '24619c07e62a5a9b9d80fb68d0f1472a4ed33a4ae113264b30c23221e320fa36',
 '.agents/skills/bmod-method/doc-templates/template-charter.md': '87a092da0e9a2795ed2600f937062d3c93e24f0b2a7bd0a3c0d4d58068d6a2d7',
 '.agents/skills/bmod-method/doc-templates/template-decision-record.md': 'c574d37e00fc040d19ab49ec4d05f302ef6a789d1e531ecc2daa2119aece1f79',
 '.agents/skills/bmod-method/doc-templates/template-design-direction.md': '2cfc1b96e74b9660362d097812da2cba17321b9e42b70f951c4b69e773601479',
 '.agents/skills/bmod-method/doc-templates/template-experiment.md': 'b8e66c612743cb9de3ebaff2a5872226f2fcef6219b2bd03c7fc6f58f5874b1a',
 '.agents/skills/bmod-method/doc-templates/template-launch.md': '36b70ca9f09a0d5d395cc0624a1fbd02dd08346e44fb2462951ec6057be67960',
 '.agents/skills/bmod-method/doc-templates/template-migration-plan.md': '274c4190fef116e596e8c26c10b373cc7d7694e37922bbc64cfa616da4547e99',
 '.agents/skills/bmod-method/doc-templates/template-narrative.md': '5aacd99e8ed55755ead75dc1148c9a414ba02508b1daeff4772a0d012be9e04e',
 '.agents/skills/bmod-method/doc-templates/template-opportunity.md': 'd1f8700d6f805e4328bb42513cf8ea9ffe9e89d8b1c3009e8ad3ca273fafa811',
 '.agents/skills/bmod-method/doc-templates/template-pitch.md': 'eaca6165909c38a22053d1117f36fbdc21fefa6a2498be804a67581a7cb41bfa',
 '.agents/skills/bmod-method/doc-templates/template-postmortem.md': 'fe22b0c213d192eea9c3cc4834a1452b227e0cbd3fdb439b63bbaebdd955b723',
 '.agents/skills/bmod-method/doc-templates/template-prd-epic.md': '11b3fbb13f62c63141b053fb573243f815ae4e5ba819e7fdc60a3fbea0113063',
 '.agents/skills/bmod-method/doc-templates/template-prd-program.md': '086d64f255004326cc2ff2245771d098adacdbab5519c23b87048a691bb01ca2',
 '.agents/skills/bmod-method/doc-templates/template-prd.md': '7646ca1c8d03d4270770a4884b0a22860287b4863e7e1d9479c28229ee9aee54',
 '.agents/skills/bmod-method/doc-templates/template-prfaq.md': 'b72634d424c3d9287abc87d27c03910d314e13de8b6d8269abaa4fc443149e8f',
 '.agents/skills/bmod-method/doc-templates/template-production-readiness.md': 'b305d03341cfc94424b78155a5349f2500e0515988f803aeb276bfa39853c358',
 '.agents/skills/bmod-method/doc-templates/template-prototype-plan.md': 'f9fad90d76a41807c2d787d16ef3bcfacc8fc00154a2b89f79f2ea30f8de15eb',
 '.agents/skills/bmod-method/doc-templates/template-security-review.md': '67bd6c806822d70da4d508c393630cf20562592709728ddc51c053126aef2a8d',
 '.agents/skills/bmod-method/doc-templates/template-solution-design.md': '5bfa1b9d6e0aef3829546f885520f9b0d45ed8103df36b5af08a76d9eb746414',
 '.agents/skills/bmod-method/doc-templates/template-srs.md': 'c07749564c5a21bc795ef6d344c88e60babc22bf9abbbd7baf12000ddd06bc89',
 '.agents/skills/bmod-method/doc-templates/template-tech-evaluation.md': 'a09f6fced66e24d171cb8cf476c9fa318c80852fb8ab0240f380addc8aa5c9d1',
 '.agents/skills/bmod-method/doc-templates/template-trigger-map.md': '476da7b196fcf972df2030aa0567773f4a31047e8ab2a739cbb700a0e6f6ed10',
 '.agents/skills/bmod-method/doc-templates/template-ux-audit.md': 'bc118145dc4e98f76d3ca8193ae5ceb8eb46950b3c701ef5e046211c32214b6e',
 '.agents/skills/bmod-method/doc-templates/template-ux-epic.md': '15c65a6879f5c224989dc9e1961ff3ab984efd0b4dec9d1c082bc44806f56d6a',
 '.agents/skills/bmod-method/doc-templates/template-ux-quick.md': 'ebd6ac88d8ba0bb3a4ad154fb8434a92b808eecaba567af294e06158f46b36a8',
 '.agents/skills/bmod-method/doc-templates/template-ux-system.md': '598b52737883160ef5ac37480f79c30a317cef361210e7743d12e8d80fd154ff',
 '.agents/skills/bmod-method/doc-templates/template-website-design.md': '69fe121f166fd11db2dab71a4975a06ec242e86006f233eec1e93e087e7df75d',
 '.agents/skills/bmod-method/help/altitudes.md': 'ce81795d4c1f924d2ba499beb77cab3a7a1a28cc2b94a922d06e4b14128e4ab5',
 '.agents/skills/bmod-method/help/analysis-skills.md': '8c5f8d52fcbaee70ff5509370c28d3ede7a05084f432ebe92ce496ba6c2c04d3',
 '.agents/skills/bmod-method/help/artifact-lifetime.md': 'e1148491b9ce1671ccb89601d065260042176ea913dfa47d8ece0ce0d8ef17d0',
 '.agents/skills/bmod-method/help/epic-sizing-and-inception.md': '128227338bd2a0e5898e216429e73ad755d52c34154d1e82745e869f713d4289',
 '.agents/skills/bmod-method/help/greenfield-vs-brownfield.md': 'b0940c7699a1cc7f5e207664c2b18964297e64bdee228ba6dad5ba8c043cd665',
 '.agents/skills/bmod-method/help/implementation-skills.md': '8690e26902d9ff1c4d664765f7e692f1ec2b2ffa5baebae35233cb6a7fa3bdbc',
 '.agents/skills/bmod-method/help/monorepo-and-polyrepo.md': 'a57c89b21041b384a9f6531aeac1a8c5a160e60f0fd6b3a9d3df65ff33080f20',
 '.agents/skills/bmod-method/help/multi-engineer-teams.md': '2711283bf4a6e95fe41f28f9f22fb0a05b89ba8456f2ec7a401e567ee4417d64',
 '.agents/skills/bmod-method/help/planning-skills.md': '12908f4e515b1a24a3ebc16356efa0704ef927a21ac935cda40484e8c6a7ece6',
 '.agents/skills/bmod-method/help/preparing-a-repo-for-agents.md': 'b138a8dc8821d54831d6a8355a159d96f591f193523922d96c361ef970cadefc',
 '.agents/skills/bmod-method/help/prototyping.md': '8371fb746cb3d93d55f2957b2e2125da985843fa11f4cd6f19f7cd5c79ece65e',
 '.agents/skills/bmod-method/help/review-choices.md': 'e90c3105d751aaf289e0e6eb57ffba588366e131a88fb4334409e1391dd36cb5',
 '.agents/skills/bmod-method/help/routing.toml': 'fc32cd8f92002b79b6b99ae589032079b76798f136490a086947dfc930a48d08',
 '.agents/skills/bmod-method/help/team-rollout.md': 'b3bec87d558767d3ceb999191487ed88923693ad05e73ee2e48e061f06d639dd',
 '.agents/skills/bmod-method/help/ticketing-and-epics.md': '33c53c6d6246f08711f048091bc5d7d11980ac4263aa91d9c4ce1f2f6b0f39af',
 '.agents/skills/bmod-method/help/ticketing-setup.md': 'cb7bb095dc5bb49c8736b0984d5ef1b1a2dc4e815fcf61a76e7c4900f2b84bd1',
 '.agents/skills/bmod-method/help/v6-to-v7.md': '4302313be2190bed7d0a0fe6439ca2e357a9ffa2bfbd5095cdda34714bd8ba7a',
 '.agents/skills/bmod-method/help/validation-skills.md': 'd03eb16aca7034fb9ba38fcdad8b1dad540f4e7867e7938518fff82fe710d859',
 '.agents/skills/bmod-method/help/why-bmad-and-sdd.md': '2fa70eb74580e47383dbc2791c610a6ff7c815a3a3a53026327d857c845557b6',
 '.agents/skills/bmod-method/help/working-in-an-organization.md': 'a4a691b54a874a78fc08859e1acfea1624ad665c06d971f0a2e14f8ef2c7d761',
 '.agents/skills/bmod-method/ingest-templates/template-discovery-workshop.md': 'e3700acc6d796d5fa271a5d84144da91f4932d2925b98d0bb8d4020fd03f94d6',
 '.agents/skills/bmod-method/ingest-templates/template-retrospective.md': 'e51eced3cb67fd058b22b64eaac8d6f87a701f20b9180ecc644fadb2c26449d7',
 '.agents/skills/bmod-method/ingest-templates/template-sprint-review.md': '04456689af18f58fea8aa632232b27edb9b594cfb6789fdcbb11a10eb0a4f3e4',
 '.agents/skills/bmod-method/ingest-templates/template-standup.md': 'bba65a9f82ab193328fc6c6e855036492de8eac181b02bc3731d56e2b84f78fe',
 '.agents/skills/bmod-method/ingest-templates/template-user-interview.md': 'f0c04b1557e0eb3d5156d6d2507ad19def26decc59775291fdc1db809c5fe9de',
 '.agents/skills/bmod-method/migration-1.toml': 'efb611e30a9f976332a5b072814166a0f0972dad9c857abd8dce48c73c437440',
 '.agents/skills/bmod-method/migration-2.toml': '32921ea00dd1648ece93b8ab4e57b073da8eb620357dcbd2ef2586e7083df667',
 '.agents/skills/bmod-method/retired.toml': '181ba4ef41ded1f5e9c32d610e69e622ebdc3dfb98afe918bb208128484ab266',
 '.agents/skills/bmod-method/roster.toml': '74a2bc5183ce7c45f9662c1521c461e61ed098d66efa16f2a3aa53646e16c4d0',
 '.agents/skills/bmod-method/scripts/frontmatter.py': 'db85dee4a7715ad5b6a672a44e7124b6b26458f8a43bd131f0efac8e2f5bcf0a',
 '.agents/skills/bmod-method/scripts/spec_lint.py': '633778fdd3901320573633e203beaae7ea19708c471a0095428b204782dd0b08',
 '.agents/skills/bmod-method/scripts/tickets.py': '5d29d13c9f117a7fc1da0473f73083d8090820a4797122f41f93c7d9791b4e27',
 '.agents/skills/merge-reviewer/SKILL.md': 'c3c58b490d50783d8aee0049cf2cb6c2345aa3e02b2128cd333b08cecf5f9b81',
 '.agents/skills/merge-reviewer/VERSION': '3b2234b65d3aa488b122baba61669c187293385c0c348b8c80a775459ccea55e',
 '.agents/skills/merge-reviewer/agents/openai.yaml': '66e231642ecfc1a94232e894c5935b21bfcc607650c8e6413740def641cfd104',
 '.agents/skills/merge-reviewer/capabilities.json': '33790445834cebeadbc69b9ca84ee0f8ac1a71cfaef7393b927cc25890292149',
 '.agents/skills/merge-reviewer/references/authoring.md': '7ebf2e1b43813fdc5574397f9a0351863c9543f3137c0bc06fca2b43cde79111',
 '.agents/skills/merge-reviewer/references/contract-boundaries-v1.md': '6239cc9d2bb2f760f34f6df403aa10947e8c0a5bbb09849f2124f716f05bc061',
 '.agents/skills/merge-reviewer/references/contract-boundaries.md': 'bf0d6cd60ce242f0955bcde694c836022f32f8f09cb85d2acc03793a74f4a0b9',
 '.agents/skills/merge-reviewer/references/dependency-review.md': '9a3103b76aa796f9c184d8d17982c8529e5f66c7f8363cc3fc006756b4cdde77',
 '.agents/skills/merge-reviewer/references/paging-workflow.md': '6415ff3f262e81153b725b083e1a0f9b81abfd17cb47aee5f299eab970d11461',
 '.agents/skills/merge-reviewer/references/report-style.md': '55dd6cf690c8a07eca8351d5ac53053b31612cde5c4305e88d7a19d54a580565',
 '.agents/skills/merge-reviewer/references/review-rules.md': '395decd126bc44e9ec91ea921deae2e5a1ad1d24205434e66e637e3c404b1d55',
 '.agents/skills/merge-reviewer/references/runtime-controls.md': '1958e9533c34e3fbf054613a621f9d3a6752ba19b2f6ca08aacb5897c88531c1',
 '.agents/skills/merge-reviewer/references/session-workflow.md': '4bc1c82e2ab59aaa69701c0c44abacc8c350d4fbe27ac7c88827bf64a94869f3',
 '.agents/skills/merge-reviewer/references/usage.md': 'f0594e83ae4fd811e711e8ec462a94e1e599042e9aa2ca6a13c136adf39858c4',
 '.agents/skills/merge-reviewer/references/workspace-review.md': '5ec4661c2dfd786a89b9efce785f9e742e646cd44d5162390b7371bdeb0e6023',
 '.agents/skills/merge-reviewer/scripts/contract_boundary.py': '5dda86b6a17f0120594ef6a77bf8a0e8d68fd358e707a3752e44cd2f5ebf7785',
 '.agents/skills/merge-reviewer/scripts/dependency_formats.py': 'ae885fe1b5c3efd506c43d79fc5965f0ae7591e6291178603cc60f2282f2c113',
 '.agents/skills/merge-reviewer/scripts/dependency_gradle.py': '0be12e1b037b36c57f2d6b27aa994a93d4ee4422cec59f6536fd403f6f496997',
 '.agents/skills/merge-reviewer/scripts/dependency_locks.py': '9bc5c8a7dc56ae2826db6898068ce821898c6ace2ea69c37634ec9eec8e3f1a3',
 '.agents/skills/merge-reviewer/scripts/dependency_maven.py': '7c334376437db097d794dc6cff387c86f0671d49d00af1464bd624f7e7fb52dc',
 '.agents/skills/merge-reviewer/scripts/dependency_npm.py': 'ad1b3768d8d9b46ed0cb190fe4af7daf20b554fd6491265356df32bcac279ac6',
 '.agents/skills/merge-reviewer/scripts/dependency_nuget.py': '9435b224113b4ef44dfe1ad639c1482b28a761615f7e97c5871c669bef46f8bb',
 '.agents/skills/merge-reviewer/scripts/dependency_public.py': 'dac97ca7bca62433f6b3f4597aa0ce979e7a897e3d36c69d0a2e7baed2e1d4e0',
 '.agents/skills/merge-reviewer/scripts/dependency_versions.py': '9b33df08c6ba2167092cae4c4377830b650c41972970c67b480ec1f37f1fe6ff',
 '.agents/skills/merge-reviewer/scripts/dependency_web_cli.py': 'fc0fe25f148674ee5c839425d9bb75393b92be0c50628d2b545ee15a298cd838',
 '.agents/skills/merge-reviewer/scripts/git_network_lease.py': '374185d44956222824b89d92d73c03cfad6f9b1c433bb4a94e255a7dd97b7bec',
 '.agents/skills/merge-reviewer/scripts/git_review_context.py': 'b8e4b0fa08c946533e30ce051c0236c9dd55d284d10e664f80585464d50ee2c1',
 '.agents/skills/merge-reviewer/scripts/merge_parent_coverage.py': '6d692d41b19fed8d98c92e74c0024901155117b5e1bf254cd55275396bf028d8',
 '.agents/skills/merge-reviewer/scripts/repair-workflow-lease-native.cs': 'ca180515c08e6195ffdb94320b65621326dc8e1f1e9d08af1541548d7857c53f',
 '.agents/skills/merge-reviewer/scripts/report_publication.py': '6718678adfb1e836086e0fc12114b985c54208d8df353f140b0456d5ae60f921',
 '.agents/skills/merge-reviewer/scripts/report_receipt.py': 'dd5a38bde66441b03cb9527286337b79c1134af0da1a863c7d946dad1447255c',
 '.agents/skills/merge-reviewer/scripts/review_author_operation.py': '5cdba1616a81e0bf6ab71088316ef6f53ce8b1e4f637de0bb09522bef9d2017e',
 '.agents/skills/merge-reviewer/scripts/review_authoring.py': '324ae781270e71b99cd89db6a8dd42db7d7384e269dbe893021874d4c31a1d93',
 '.agents/skills/merge-reviewer/scripts/review_checkpoint.py': 'ff3644b39e467308b2d321cb14a6aec4a0fd4e6469a4c36e523dff21181ae8ef',
 '.agents/skills/merge-reviewer/scripts/review_content.py': '2c6889484c3b5602f4d109e17b62f6be167a6d25d8d181d3f9e0b466a2c657a4',
 '.agents/skills/merge-reviewer/scripts/review_coordinator.py': '7b5c2f2132eb4b356ce202361c4a07bca053aabb7dd5e55c54a5c9bf13bb4c27',
 '.agents/skills/merge-reviewer/scripts/review_coverage.py': '3cfd8432bc9dcf757829a1233c234d00a86ac9ec2fd9378f67d9e3e2cd138e32',
 '.agents/skills/merge-reviewer/scripts/review_dependencies.py': '2d4cfdf02388ffcdf9a186f1405bd3c733fa4ef1c90ef1eb3b7a8943a1e44f37',
 '.agents/skills/merge-reviewer/scripts/review_diagnostics.py': 'e5c48d89fe80b26f05ea0988fad12841ad16adb65c63658fd804d861fa297703',
 '.agents/skills/merge-reviewer/scripts/review_finding.py': 'b6c1f999dc5979f09465140b8d759ae254ae32756755a51cd138f03e358e8920',
 '.agents/skills/merge-reviewer/scripts/review_flow.py': '72115b9d36c68363cfb60a1395d2f9d3992db7bd103939dc5ef9f0211b84239d',
 '.agents/skills/merge-reviewer/scripts/review_hunks.py': 'a676613b871e825536f040a765f9c6787d6f27e6f20b8f85d64a0b0a183e20b8',
 '.agents/skills/merge-reviewer/scripts/review_manifest_recovery.py': '17797b2971ad310eea344ef85c36933c8773fc5e397943aecefeba28fcf17e8b',
 '.agents/skills/merge-reviewer/scripts/review_operation_schema.py': '54c57172518f636e60353d4180cc413c6026d5e8173c0d1ed9ff56e085e2c01a',
 '.agents/skills/merge-reviewer/scripts/review_outcomes.py': 'c39e78bf2dd5d777fb83b210e89c279d1bb3570d33ae69ace94ad87f214e03b8',
 '.agents/skills/merge-reviewer/scripts/review_paging.py': '50f477ac9a413e0706f0bd4925159afdd4e718c48d3617316a637a6555dcaa7a',
 '.agents/skills/merge-reviewer/scripts/review_policy.py': '75994a43edca85100af5062d1da69adc71c3be233f0210e64fa9c0556b4ef57e',
 '.agents/skills/merge-reviewer/scripts/review_projection.py': 'be324c2e40bd153551d2a9c24a182eae3eb38c4a6011a32a2774ee83869bca8c',
 '.agents/skills/merge-reviewer/scripts/review_report.py': 'd4bc4bbcbc8439425ebae172d57872e5e642a3dba175b2ed6902c91cfb5a3f0f',
 '.agents/skills/merge-reviewer/scripts/review_runtime.py': '4690a58ce65ac70e13db1dc9b2391322aa3b1e78f6f91804d1e7d1b14f8d3ba5',
 '.agents/skills/merge-reviewer/scripts/review_search.py': '55347a057937950892852bde644b5d3778c9882fac6aa3a27335e1c8e9dbc2c6',
 '.agents/skills/merge-reviewer/scripts/review_session.py': '11411ad1bd9fb89485d1c1d8a389b6a315d164ba37835662560a376d3e3fa291',
 '.agents/skills/merge-reviewer/scripts/review_validation.py': '74906a08abd0dd39351c54821e4868f2b47d9b7d5b9115538e27ea283be20d55',
 '.agents/skills/merge-reviewer/scripts/review_views.py': '8bc0ed257f1ce38b3d10b85c4444bf42391fb2b23f267aeadc3e3eb10cd33497',
 '.agents/skills/merge-reviewer/scripts/review_web.py': '181c4ff2c17535e2176180b9de8506f80c940235222a80f9d0aee155138bd4c9',
 '.agents/skills/merge-reviewer/scripts/review_workspace.py': 'b15d734b3a65975192b911353c43cf5b496ea40a72c71b88d0b7f410e961099f',
 '.agents/skills/merge-reviewer/scripts/windows-lease-process.cs': 'fc3ec2b804295150b825aa1ce1ef03799d5e1dda17ab8cd0d96d7a5031508ae7',
 '.agents/skills/merge-reviewer/scripts/windows-local-lease.cs': 'a6d5fc292d730bff9c7f4b36ad8a7e5eaaa43c58ce9124c636ed5b140ca1ab0b',
 '.agents/skills/merge-reviewer/scripts/windows-local-lease.ps1': '82bab331d3fc26ef537c59bc97d1670e193ab61f0f2c20eb40989e42878dcc0f',
 '.agents/skills/merge-reviewer/scripts/windows_local_lease.py': '7b6a8d45245044f767ca2fc04d9ebdb3855be9d0515007d78afca3ca8b8c325d',
 '.agents/skills/merge-reviewer/scripts/workspace_report.py': 'a90c13055edc9b36ececf48ece32684e0be66fad91375e8c92f82b44c2a67632',
 '.agents/skills/output-style/SKILL.md': '81242c4ade01f2fe1dba1a83cdacfb3eae9225da71d414b57f383454141452c9',
 '.agents/skills/output-style/agents/openai.yaml': 'e12a71c6a619ca42cb29bf553959c83ee428cc3e0224e9c3890394a0a4c7c3a3',
 '.agents/skills/output-style/references/examples.md': 'dd4ef423b59527199e5edb4de75fb0fba4e43d12704bf6d0cfa9c3dffa51c61a',
 '.agents/skills/release-reviewer/SKILL.md': 'd600a1fed772d6106fc17f22443a834e9fc72b43b379add819a18544079cd3a7',
 '.agents/skills/release-reviewer/VERSION': '355a2e14f6a7f2cb387d9d3b75a3550980d020ee1d005b139b62290c1645068a',
 '.agents/skills/release-reviewer/agents/openai.yaml': '942fe9ffa49d82c5ad1380d0cd960f0d37467c8bcea99f99fde67bbe1b2acfee',
 '.agents/skills/release-reviewer/references/evidence-workflow.md': 'c2c12b4e84cab5c445c641a5aba9c108709a79b294f28499d8d40a40db456fd0',
 '.agents/skills/release-reviewer/references/fast-session.md': 'd3a1e7e72de26be43658a7e7022d95ed9f1cca86e8f0e5c4a048db506cb1d7d2',
 '.agents/skills/release-reviewer/references/group-review.md': '7cbde2721a05af396a955d335fc26025a07cd8e6afc9546cc7b844ea06c0b91b',
 '.agents/skills/release-reviewer/references/report-style.md': '4234adaa275f000632407140dc8a5c04a57e8eb1c75d62fab61ade239a35aacc',
 '.agents/skills/release-reviewer/references/resource-checks.md': 'f95a45a24cf1187abba56146a46654db11054f8de44a780169b6246a6dd2e93a',
 '.agents/skills/release-reviewer/references/review-examples.md': '4b52716742db6e8ddcf9f6abeb0e7132c7a3505f917955b923db4dab9d1bfd11',
 '.agents/skills/release-reviewer/references/review-extensions.md': 'c1fc2875748ec20c176d2afe37c5e6fa7fd76021608546e133aef70f1d1ff1bb',
 '.agents/skills/release-reviewer/references/review-rules.md': '61b36f1d04f4c6bea480c817dca8e053e762d5b62d3a23dad1594dd2abe6f7e4',
 '.agents/skills/release-reviewer/references/runtime-controls.md': '0faca777276ae0b47eab941c2472f5c3be0971db3c65d81df8c748c63ba8bbf1',
 '.agents/skills/release-reviewer/references/session-details.md': '4cbc07d44edc2c7e302affa4eabc38bf5926fcd307d905a44ad9410fd605109b',
 '.agents/skills/release-reviewer/references/session-workflow.md': '4f5be844a5199339bdf5fd46750c1defe73539db51a22f9bdd6b2b8d9d62e59e',
 '.agents/skills/release-reviewer/release-capabilities.json': '8fc329db2e2cd94251eb2ad6e046c23913f9f0a794f94fb64dc7ead70e6f3c43',
 '.agents/skills/release-reviewer/scripts/chain_review.py': '7819d6742c7f5f8ee4f437e9741dd02f70ece93fb86e7a2080077c10317b86ea',
 '.agents/skills/release-reviewer/scripts/coverage_policy.py': 'cc036e79496c88e018befceb407205d75b7cb4bafda71911af2959842982b2d1',
 '.agents/skills/release-reviewer/scripts/evidence.py': '8a4bac32deace08db0c9c9150368d8bc2094fb023465a94bc7c03fa9db453c73',
 '.agents/skills/release-reviewer/scripts/frozen_evidence.py': 'df8a10dbb0b713822be89e7c3c79d1f9a307afec101f929065293a8c08af4eb6',
 '.agents/skills/release-reviewer/scripts/git_network_lease.py': '84422b5739531a674f6b8fb761b9769eb08dbc2ef9e7ca3b8a4acf85a9858f51',
 '.agents/skills/release-reviewer/scripts/git_review_context.py': '64ccc40000207e4016b46c87f9a99542d0955a29fd4268181e88bab3dbc6fdd7',
 '.agents/skills/release-reviewer/scripts/git_support.py': '4d453afb7bfe9ca1bafad1d2e41ad7c5a6d9c83f64b15841be203b7c56411638',
 '.agents/skills/release-reviewer/scripts/group_context.py': 'dad6acceeaed516a5adf8722e74d8c0febfe597402236fb6ce3b68fbaaf2cd3f',
 '.agents/skills/release-reviewer/scripts/merge_parent_coverage.py': '74bd4f88ce9732cf412381d52f7678f235347a278eb08b0677eec8c947980a4f',
 '.agents/skills/release-reviewer/scripts/release_candidates.py': '9c37a73cb47cf272916914e3cdce3535bd5848968919cef94d6fd6a49d8a3687',
 '.agents/skills/release-reviewer/scripts/release_report.py': '39f8039e395fd0961c30213d15e85aec44e781f348872f8746c6ded64bed0b38',
 '.agents/skills/release-reviewer/scripts/repair-workflow-lease-native.cs': 'ca180515c08e6195ffdb94320b65621326dc8e1f1e9d08af1541548d7857c53f',
 '.agents/skills/release-reviewer/scripts/resource_rules.py': '0f6b950f3314233bc927bed98fa6c4fde31da9c72b46aed031414457c077ea4b',
 '.agents/skills/release-reviewer/scripts/review_coordinator.py': 'ebc0231c3c3510c340e3fa866c011728b75fd16442e57909288fb1acbebfbe7e',
 '.agents/skills/release-reviewer/scripts/review_flow.py': '222fab498da0b22e3af07095e2d9cbb3cc5fa7d81a189427d3154e1dd9528ce6',
 '.agents/skills/release-reviewer/scripts/review_history.py': '6b5646198b4b571b58a221728eb67ebd9d3685ae9e428a9c40a61c0defa9e58c',
 '.agents/skills/release-reviewer/scripts/review_paging.py': '7547c3692a8eca3e253c5077ad2363d401b77c3f580751dde89e66d523238a51',
 '.agents/skills/release-reviewer/scripts/review_readonly.py': 'c4c34062e04df454bcaac93a49694a9720180a353211657d253b0a023309fea8',
 '.agents/skills/release-reviewer/scripts/review_redaction.py': '46afcd3c6fcb81105d6ef5fbf96dd33a526d9657e508e93cff535303a83b2e4c',
 '.agents/skills/release-reviewer/scripts/review_runtime.py': 'fb8fcfcdec361518816ba8d76041ab31230a148ba6853bed82ec185833d93cbb',
 '.agents/skills/release-reviewer/scripts/review_session.py': '8c5ffbad1eff994e72fed6801e7f775496828ffc963a65e7903ceb8ec615d38b',
 '.agents/skills/release-reviewer/scripts/review_sync_refs.py': '694dd0d3d5037e5d2652cfe4d0e747f7fa5168164170e0ac4c86aff6bc158ead',
 '.agents/skills/release-reviewer/scripts/review_worklist.py': 'df4b3bb3538e8ac5f23c3613e9ccfb0b0570b1466bbeb8360c1465332fb71e88',
 '.agents/skills/release-reviewer/scripts/rollout_review.py': '64e726edbf63b70f0f186cd230a44a60eb29cce8e59e1b9e7639a7a4847d959a',
 '.agents/skills/release-reviewer/scripts/windows-lease-process.cs': 'fc3ec2b804295150b825aa1ce1ef03799d5e1dda17ab8cd0d96d7a5031508ae7',
 '.agents/skills/release-reviewer/scripts/windows-local-lease.cs': 'a6d5fc292d730bff9c7f4b36ad8a7e5eaaa43c58ce9124c636ed5b140ca1ab0b',
 '.agents/skills/release-reviewer/scripts/windows-local-lease.ps1': '82bab331d3fc26ef537c59bc97d1670e193ab61f0f2c20eb40989e42878dcc0f',
 '.agents/skills/release-reviewer/scripts/windows_local_lease.py': '7b6a8d45245044f767ca2fc04d9ebdb3855be9d0515007d78afca3ca8b8c325d',
 '.agents/skills/security-reviewer/SKILL.md': '29e3875b127a82b4faa82ddccef6e861b7b2d09c83d52dda7f8dd72dd6e966cf',
 '.agents/skills/security-reviewer/VERSION': 'e9dd8507f4bf0c6f42458e41aea833ad0bd3f6127272335eee9bf4d58541ed67',
 '.agents/skills/security-reviewer/agents/openai.yaml': 'a7c353973e0dc135eec9790985a24c1ef0fb649e4cafcc433804ce264f6f0075',
 '.agents/skills/security-reviewer/references/draft.md': 'e0cb89cbe4b1af23a25bee47ddc60966b79568c80652bbe68de7e4b48f46e96b',
 '.agents/skills/security-reviewer/references/review.md': '46933980697517383471307ad65c4e24412ea43a3754118b72692a378cee209a',
 '.agents/skills/security-reviewer/references/session.md': 'edc2306ff3f45f20c61b4f024f7895d4c4f19ef93edd6e7d9567f10855e7c7a5',
 '.agents/skills/security-reviewer/scripts/evidence.py': '07b54636d8fc24c2d82dda22c1194d52655d11079ab51a62e176c8af222fc17e',
 '.agents/skills/security-reviewer/scripts/report.py': '8fdb72145b38ae3f8c2eb6f76dee83fa3b9544f9d6ec825f1ff5083b0054e81f',
 '.agents/skills/security-reviewer/scripts/review_session.py': '2d7797fe263e4bb7b5287e519562e36da1ea9a8e1d8f935cb95f098a58b12d0b',
 '.agents/skills/wk-build/SKILL.md': '38a190603448bd08f41a8e2dbaa1d2a8339022a23b29d550e7f82f8736401e7a',
 '.agents/skills/wk-goal/SKILL.md': 'f47bffa368fca6ccbd439ad7d6b82541da969bd6aaf67e0d7e4bb88a90518d30',
 '.agents/skills/wk-plan/SKILL.md': 'a8825660a00c7ea88f0af3e52666066dccbc1e35edbef55896d5abe2a4d7689b',
 '.agents/skills/wk-project/SKILL.md': 'd424139d0eac06aa65b8a6581ccc5ef824544511cbe573fdb637526990addca5',
 '.agents/skills/wk-verify/SKILL.md': 'bf52cf08d3baaab36412bd531dda12517a358e41ce634a1a48638922ae2b0518'}
SPECIAL_RULES = {'mergeRequestReview': 'branch-review-handoff-manual-comment',
 'releaseReview': 'entry-branches-diff-linked-local-heads-v3-single-repo-report',
 'sourceReferences': 'Repo/path'}


class KitError(Exception):
    pass


class UnknownPackageIdentity(KitError):
    pass


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest_file(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            value.update(chunk)
    return value.hexdigest()


def fail(message: str) -> None:
    raise KitError(message)


def safe_relative(raw: str) -> PurePosixPath:
    if not raw or "\\" in raw or "\x00" in raw:
        fail("組合包路徑無效。")
    relative = PurePosixPath(raw)
    if relative.is_absolute() or relative.as_posix() != raw or not relative.parts or any(part in ("", ".", "..") for part in relative.parts):
        fail("組合包路徑超出允許範圍。")
    if any(part[-1:] in (".", " ") or any(character in part for character in '<>:"|?*') for part in relative.parts):
        fail("組合包包含 Windows 不支援的檔名。")
    if any(re.fullmatch(r"(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part, re.IGNORECASE) for part in relative.parts):
        fail("組合包包含 Windows 保留檔名。")
    return relative


def checked_root(value: Path) -> Path:
    try:
        root = value.resolve(strict=True)
    except OSError as error:
        fail(f"安裝目錄無法讀取：{error}")
    if not root.is_dir():
        fail("請選擇有效的安裝資料夾。")
    return root


def stage_path(value: Path) -> Path:
    """Transactions can exceed MAX_PATH even when installed files do not."""
    text = str(value.absolute())
    if os.name == "nt" and not text.startswith("\\\\?\\"):
        return Path("\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text)
    return value


def assert_safe(root: Path, relative: str | PurePosixPath, *, allow_missing: bool = False) -> Path:
    relative = safe_relative(str(relative))
    root = root.resolve()
    candidate = root.joinpath(*relative.parts)
    # Resolving the whole path first would follow links before we can reject them.
    current = root
    for part in relative.parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            if allow_missing:
                break
            continue
        if stat.S_ISLNK(info.st_mode) or _is_reparse_point(current, info):
            fail(f"管理路徑含有 symbolic link 或 junction：{relative.as_posix()}")
    try:
        candidate.resolve(strict=False).relative_to(root)
    except (OSError, ValueError):
        fail("管理路徑超出 Group 工作目錄。")
    return candidate


def _is_reparse_point(path: Path, info: os.stat_result) -> bool:
    if os.name != "nt":
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def assert_regular_file(path: Path, max_bytes: int) -> None:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or _is_reparse_point(path, info) or info.st_size > max_bytes:
        fail(f"檔案不是安全的一般檔案，或超過容量限制：{path.name}")


def read_regular(path: Path, max_bytes: int = 12 * 1024 * 1024) -> bytes:
    assert_regular_file(path, max_bytes)
    return path.read_bytes()


def hash_tree(root: Path, path: Path) -> dict[str, str]:
    if not path.exists():
        fail(f"安裝的資料夾不存在：{path.name}")
    if not path.is_dir() or path.is_symlink() or _is_reparse_point(path, path.lstat()):
        fail(f"安裝路徑不是安全的一般資料夾：{path.name}")
    result: dict[str, str] = {}
    count = 0
    for current, dirs, files in os.walk(path, followlinks=False):
        base = Path(current)
        for name in list(dirs):
            child = base / name
            info = child.lstat()
            if stat.S_ISLNK(info.st_mode) or _is_reparse_point(child, info):
                fail("已安裝 Skill 含有 symbolic link 或 junction。")
        for name in files:
            child = base / name
            info = child.lstat()
            if not stat.S_ISREG(info.st_mode) or _is_reparse_point(child, info):
                fail("已安裝 Skill 含有 symbolic link 或特殊檔案。")
            count += 1
            if count > COUNT_LIMIT or info.st_size > FILE_LIMIT:
                fail("已安裝 Skill 超過檔案數或單檔容量限制。")
            result[child.relative_to(path).as_posix()] = digest_file(child)
    return dict(sorted(result.items()))


def extract_zip(path: Path) -> dict[str, bytes]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > ARCHIVE_LIMIT:
        fail("組合包 ZIP 不存在或超過 80 MB 限制。")
    entries: dict[str, bytes] = {}
    names: set[str] = set()
    expanded = 0
    try:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
            if not members or len(members) > COUNT_LIMIT:
                fail("組合包 ZIP 檔案數量不符限制。")
            for member in members:
                relative = safe_relative(member.filename.rstrip("/"))
                key = relative.as_posix().casefold()
                if key in names:
                    fail("組合包 ZIP 含有重複路徑。")
                names.add(key)
                mode = member.external_attr >> 16
                if stat.S_ISLNK(mode) or member.flag_bits & 1:
                    fail("組合包 ZIP 含有連結或加密檔案。")
                if member.is_dir():
                    continue
                if member.file_size > FILE_LIMIT or member.compress_size and member.file_size / member.compress_size > 300:
                    fail("組合包 ZIP 含有超過容量限制的檔案。")
                expanded += member.file_size
                if expanded > EXPANDED_LIMIT:
                    fail("組合包 ZIP 解壓容量超過 400 MB。")
                content = archive.read(member)
                if len(content) != member.file_size:
                    fail("組合包 ZIP 檔案長度驗證失敗。")
                entries[relative.as_posix()] = content
    except (OSError, zipfile.BadZipFile, RuntimeError, EOFError) as error:
        fail(f"組合包 ZIP 無法驗證：{error}")
    return entries


def extract_tar_xz(path: Path) -> dict[str, bytes]:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > ARCHIVE_LIMIT:
        fail("VSIX 內附組合包不存在或超過 80 MB 限制。")
    entries: dict[str, bytes] = {}
    names: set[str] = set()
    expanded = 0
    try:
        with tarfile.open(path, mode="r:xz") as archive:
            for member in archive:
                relative = safe_relative(member.name)
                key = relative.as_posix().casefold()
                if key in names:
                    fail("VSIX 內附 TAR.XZ 含有重複路徑。")
                names.add(key)
                if not member.isfile() or member.issym() or member.islnk() or member.isdev() or member.isfifo() or member.size < 0:
                    fail("VSIX 內附 TAR.XZ 含有連結或特殊檔案。")
                if member.size > FILE_LIMIT:
                    fail("VSIX 內附 TAR.XZ 含有超過 64 MB 的單一檔案。")
                expanded += member.size
                if expanded > EXPANDED_LIMIT or len(entries) >= COUNT_LIMIT:
                    fail("VSIX 內附 TAR.XZ 解壓容量超過限制。")
                stream = archive.extractfile(member)
                if stream is None:
                    fail("VSIX 內附 TAR.XZ 檔案無法讀取。")
                data = stream.read(FILE_LIMIT + 1)
                if len(data) != member.size:
                    fail("VSIX 內附 TAR.XZ 檔案長度驗證失敗。")
                entries[relative.as_posix()] = data
    except (OSError, lzma.LZMAError, tarfile.TarError, EOFError) as error:
        fail(f"VSIX 內附 TAR.XZ 無法驗證：{error}")
    return entries


def parse_manifest(entries: dict[str, bytes], expected_version: str) -> tuple[dict[str, Any], dict[str, bytes]]:
    manifest_path = f"{ROOT}/manifest.json"
    raw = entries.get(manifest_path)
    if raw is None:
        fail("組合包缺少 workflow-kit manifest。")
    if len(raw) > 1024 * 1024:
        fail("組合包 manifest 超過容量限制。")
    try:
        manifest = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        fail("組合包 manifest 格式無效。")
    if not isinstance(manifest, dict) or manifest.get("schema") != BUNDLE_SCHEMA or manifest.get("package") != PACKAGE:
        fail("組合包名稱或契約版本不支援。")
    if manifest.get("version") != expected_version or expected_version != VERSION:
        fail(f"WorkflowKit 版本與安裝器 {expected_version} 不相容；請使用同一 Release 的 ZIP 與安裝器。")
    if manifest.get("workspaceContract") != WORKSPACE_CONTRACT:
        fail("組合包 workflow contract 與 GitLab Workspace 不相容。")
    expected_upstream = {
        key: {field: value for field, value in source.items() if field != "root"}
        for key, source in UPSTREAM.items()
    }
    if manifest.get("upstream") != expected_upstream:
        fail("組合包引用的上游 Skills 版本或 SHA-256 與此版安裝器的固定來源不符。")
    expected_profile = {
        "name": "GitlabWorkSpace", "knowledgeRoot": "wiki/", "specialRules": SPECIAL_RULES,
        "files": PROFILE_HASHES,
    }
    if manifest.get("customProfile") != expected_profile or manifest.get("sourceSummary") != SOURCE_SUMMARY:
        fail("組合包 Group 專用規則或來源摘要與目前工作台契約不符。")
    overlays = manifest.get("overlays")
    if not isinstance(overlays, dict) or set(overlays) != set(OVERLAY_HASHES):
        fail("Declared overlay set is missing or invalid.")
    for overlay_id, overlay in overlays.items():
        overlay_digest = digest(json.dumps(overlay, ensure_ascii=False, sort_keys=True,
                                           separators=(",", ":")).encode("utf-8"))
        if overlay_digest != OVERLAY_HASHES[overlay_id]:
            fail(f"Pinned {overlay_id} overlay manifest digest does not match.")
    skill_names = manifest.get("skills")
    files = manifest.get("files")
    if not isinstance(skill_names, list) or skill_names != sorted(managed_skills()):
        fail("組合包 Skills 與固定來源不一致。")
    if not isinstance(files, dict) or not files:
        fail("組合包缺少逐檔 SHA-256 清單。")
    payload_digest = digest(json.dumps(files, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":")).encode("utf-8"))
    if manifest.get("payloadSha256") != payload_digest:
        fail("Final payload digest does not match its manifest.")
    payload: dict[str, bytes] = {}
    prefix = f"{ROOT}/payload/"
    for name, content in entries.items():
        if name.startswith(prefix):
            relative = safe_relative(name[len(prefix):]).as_posix()
            payload[relative] = content
    if set(files) != set(payload):
        fail("組合包 payload 與 manifest 逐檔清單不一致。")
    for name, expected_digest in PROFILE_HASHES.items():
        relative = f".agents/gitlab-workspace-kit/{name}"
        if relative not in payload or digest(payload[relative]) != expected_digest or files.get(relative) != expected_digest:
            fail(f"GitLab Workspace 專用規則 SHA-256 不符：{name}")
    for relative, content in payload.items():
        if not isinstance(files.get(relative), str) or digest(content) != files[relative].lower():
            fail(f"組合包檔案 SHA-256 不符：{relative}")
    sources: dict[str, bytes] = {}
    sources_prefix = f"{ROOT}/sources/"
    for name, content in entries.items():
        if name.startswith(sources_prefix):
            relative = safe_relative(name[len(sources_prefix):]).as_posix()
            sources[relative] = content
    if set(sources) != {source["asset"] for source in UPSTREAM.values()}:
        fail("組合包缺少固定上游來源 ZIP。")
    for source in UPSTREAM.values():
        if digest(sources[source["asset"]]) != source["sha256"]:
            fail(f"上游來源 ZIP SHA-256 不符：{source['asset']}")
    expected_outer = {manifest_path, f"{ROOT}/install.py", f"{ROOT}/README.md"} | {name for name in entries if name.startswith(f"{ROOT}/payload/") or name.startswith(f"{ROOT}/framework/") or name.startswith(f"{ROOT}/sources/") or name.startswith(f"{ROOT}/repository-payload/")}
    if set(entries) != expected_outer:
        fail("組合包包含不允許的額外檔案。")
    framework = {name[len(f"{ROOT}/framework/"):]: content for name, content in entries.items() if name.startswith(f"{ROOT}/framework/")}
    original_wiki = _read_pinned_zip(sources[UPSTREAM["codebase-wiki"]["asset"]], UPSTREAM["codebase-wiki"])
    if framework != original_wiki:
        fail("Codebase LLM Wiki framework 內容與固定 Release ZIP 不一致。")
    _verify_upstream_payload(payload, original_wiki, sources, skill_names, overlays)
    if manifest.get("profiles") != PROFILE_MANIFESTS or manifest.get("capabilities") != PROFILE_MANIFESTS["group"]["capabilities"]:
        fail("Workflow profile metadata differs from this release's reviewed profiles.")
    native = {name[len(f"{ROOT}/repository-payload/"):]: content for name, content in entries.items() if name.startswith(f"{ROOT}/repository-payload/")}
    profile = PROFILE_MANIFESTS["repository"]
    if {name: digest(content) for name, content in native.items()} != profile["files"]:
        fail("Native repository payload differs from its reviewed profile.")
    _verify_upstream_payload(native, original_wiki, sources, skill_names, profile["overlays"])
    return manifest, payload


def _read_pinned_zip(data: bytes, source: dict[str, str]) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for member in archive.infolist():
                name = safe_relative(member.filename.rstrip("/"))
                if member.is_dir():
                    continue
                if not name.parts[0] == source["root"]:
                    fail("Codebase LLM Wiki 上游 ZIP 根目錄無效。")
                result[name.relative_to(PurePosixPath(source["root"])).as_posix()] = archive.read(member)
    except (zipfile.BadZipFile, RuntimeError, OSError) as error:
        fail(f"固定 Codebase LLM Wiki ZIP 無法讀取：{error}")
    return result


def _verify_upstream_payload(payload: dict[str, bytes], wiki: dict[str, bytes], sources: dict[str, bytes],
                              skill_names: list[str], overlays: dict[str, Any]) -> None:
    expected: dict[str, bytes] = {}
    expected_bmad_runtime: dict[str, bytes] = {}
    for relative, content in wiki.items():
        skill = ".agents/skills/codebase-wiki/"
        if relative.startswith(skill):
            expected[relative] = content
    for source_id in ("merge-reviewer", "release-reviewer", "security-reviewer"):
        source = UPSTREAM[source_id]
        with zipfile.ZipFile(io.BytesIO(sources[source["asset"]])) as archive:
            for member in archive.infolist():
                name = safe_relative(member.filename.rstrip("/"))
                if member.is_dir():
                    continue
                if not name.as_posix().startswith(source_id + "/"):
                    fail(f"{source_id} archive has an unexpected root.")
                destination = f".agents/skills/{name.as_posix()}"
                expected[destination] = archive.read(member)
    bmad_source = UPSTREAM["bmad-method"]
    for relative, content in _read_pinned_zip(sources[bmad_source["asset"]], bmad_source).items():
        if relative.startswith(".agents/skills/") and external_bmad_path(relative):
            expected[relative] = content
        elif relative.startswith("_bmad/"):
            expected_bmad_runtime[relative] = content
        else:
            fail(f"BMAD archive contains an unexpected installation path: {relative}")
    if {name: payload.get(name) for name in expected_bmad_runtime} != expected_bmad_runtime:
        fail("BMAD shared runtime differs from the pinned Codex installation.")
    if {name for name in payload if name.startswith("_bmad/")} != set(expected_bmad_runtime):
        fail("BMAD shared runtime contains missing or undeclared files.")

    all_upstream_paths = set(expected)
    added_paths: set[str] = set()
    replaced_paths: dict[str, dict[str, str]] = {}
    for overlay_id, overlay in overlays.items():
        if not isinstance(overlay, dict) or set(overlay) != {"added", "replaced"}:
            fail(f"Invalid {overlay_id} overlay declaration.")
        added, replaced = overlay.get("added"), overlay.get("replaced")
        if not isinstance(added, dict) or not isinstance(replaced, dict):
            fail(f"Invalid {overlay_id} overlay file maps.")
        for relative, expected_digest in added.items():
            safe = safe_relative(relative).as_posix()
            if (not safe.startswith(".agents/skills/") or safe in expected or safe in added_paths
                    or not isinstance(expected_digest, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_digest)
                    or safe not in payload or digest(payload[safe]) != expected_digest):
                fail(f"Undeclared or invalid overlay addition: {safe}")
            added_paths.add(safe)
        for relative, record in replaced.items():
            safe = safe_relative(relative).as_posix()
            if (not safe.startswith(".agents/skills/") or safe not in expected or safe in replaced_paths
                    or not isinstance(record, dict) or set(record) != {"upstream_sha256", "overlay_sha256"}
                    or digest(expected[safe]) != record.get("upstream_sha256")
                    or safe not in payload or digest(payload[safe]) != record.get("overlay_sha256")):
                fail(f"Undeclared or invalid overlay replacement: {safe}")
            replaced_paths[safe] = record

    upstream_skill_names = {PurePosixPath(name).parts[2] for name in all_upstream_paths if name.startswith('.agents/skills/')}
    kit_skill_files = {
        name: expected_digest
        for name, expected_digest in PROFILE_MANIFESTS["repository"]["files"].items()
        if name.startswith(".agents/skills/") and PurePosixPath(name).parts[2] not in upstream_skill_names
    }
    for relative, expected_digest in kit_skill_files.items():
        if relative not in payload or digest(payload[relative]) != expected_digest:
            fail(f"Kit Skill differs from the pinned common resource: {relative}")

    allowed_paths = {name for name in all_upstream_paths if name.startswith('.agents/skills/')} | added_paths | set(kit_skill_files)
    actual_skill_paths = {name for name in payload if name.startswith(".agents/skills/")}
    if actual_skill_paths != allowed_paths:
        fail("Payload includes missing upstream files or undeclared overlay files.")
    for relative, original in expected.items():
        if relative not in replaced_paths and payload.get(relative) != original:
            fail(f"Undeclared upstream file difference: {relative}")

    expected_profiles = {
        ".agents/gitlab-workspace-kit/profile.md",
        ".agents/gitlab-workspace-kit/group-instructions.md",
        ".agents/gitlab-workspace-kit/legacy-cleanup.md",
    }
    expected_skill_names = sorted({PurePosixPath(name).parts[2] for name in actual_skill_paths})
    extensions = {name: digest(content) for name, content in payload.items()
                  if name in (".agents/gitlab-workspace-kit/run.py", ".agents/gitlab-workspace-kit/review_launch.py",
                              ".agents/gitlab-workspace-kit/runner-capabilities.json")
                  or name.startswith((".agents/gitlab-workspace-kit/scripts/", ".agents/gitlab-workspace-kit/references/"))}
    if extensions != KIT_EXTENSION_FILES:
        fail("Kit extensions differ from the pinned common resources.")
    if (set(payload) != expected_profiles | actual_skill_paths | set(KIT_EXTENSION_FILES) | set(expected_bmad_runtime)
            or not expected_profiles.issubset(payload)):
        fail("Payload contains undeclared files outside the Skills and workspace profile.")
    if skill_names != expected_skill_names or set(expected_skill_names) != managed_skills():
        fail("Skill names differ from the exact upstream and overlay composition.")
    if any(not payload.get(f".agents/skills/{name}/SKILL.md") for name in expected_skill_names):
        fail("A Skill entry point is missing.")

def import_package(archive: Path, archive_format: str, expected_version: str) -> tuple[dict[str, Any], dict[str, bytes]]:
    if not re.fullmatch(r"\d+\.\d+\.\d+", expected_version):
        fail("GitLab Workspace 版本格式無效。")
    entries = extract_zip(archive) if archive_format == "zip" else extract_tar_xz(archive)
    return parse_manifest(entries, expected_version)


class KitInstallLock:
    def __init__(self, path: Path):
        self.path = path
        self.stream: Any = None

    def __enter__(self) -> "KitInstallLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        info = self.path.lstat() if self.path.exists() or self.path.is_symlink() else None
        if info and (not stat.S_ISREG(info.st_mode) or _is_reparse_point(self.path, info)):
            fail("套件安裝鎖不是安全的一般檔案。")
        self.stream = self.path.open("a+b")
        self.stream.seek(0, os.SEEK_END)
        if self.stream.tell() == 0:
            self.stream.write(b"\0")
            self.stream.flush()
        self.stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, BlockingIOError):
            self.stream.close()
            self.stream = None
            fail("另一個 GitLab Workspace 套件安裝仍在執行，請稍後重試。")
        return self

    def __exit__(self, *_: object) -> None:
        if not self.stream:
            return
        with contextlib.suppress(OSError):
            self.stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.stream.fileno(), fcntl.LOCK_UN)
        self.stream.close()


def parse_json_lines(output: str) -> dict[str, Any]:
    for line in reversed(output.splitlines()):
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    fail("Codebase LLM Wiki installer 未回傳有效 JSON。")


def copy_safe_tree(source: Path, destination: Path) -> None:
    if source.is_symlink() or not source.is_dir():
        fail(f"安裝輸入不是安全資料夾：{source.name}")
    destination.mkdir(parents=True, exist_ok=True)
    for entry in source.iterdir():
        if entry.is_symlink() or _is_reparse_point(entry, entry.lstat()):
            fail(f"安裝輸入含有 link：{entry.name}")
        target = destination / entry.name
        if entry.is_dir():
            copy_safe_tree(entry, target)
        elif entry.is_file():
            shutil.copy2(entry, target)
        else:
            fail("安裝輸入含有特殊檔案。")


def native_wiki_preview(root: Path, stage: Path, framework: Path, has_wiki: bool) -> tuple[dict[str, Any], Path]:
    target = stage / "native-target"
    target.mkdir()
    agents = assert_safe(root, "AGENTS.md", allow_missing=True)
    if agents.exists():
        (target / "AGENTS.md").write_bytes(read_regular(agents, FILE_LIMIT))
    for relative in ("Codex.md", ".codex/config.toml", ".codex/hooks.json"):
        existing = assert_safe(root, relative, allow_missing=True)
        if existing.exists():
            output = target / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(read_regular(existing, 4 * 1024 * 1024))
    old_skill = assert_safe(root, ".agents/skills/codebase-wiki", allow_missing=True)
    if old_skill.exists():
        copy_safe_tree(old_skill, target / ".agents/skills/codebase-wiki")
    installer = framework / ".agents/skills/codebase-wiki/scripts/install-framework.py"
    if not installer.is_file():
        fail("固定 Codebase LLM Wiki ZIP 缺少官方 Codex installer。")
    operation = "upgrade" if has_wiki else "install"
    command = [sys.executable, "-X", "utf8", "-B", str(installer), operation, "--target", str(target),
               "--surface", "codex", "--guard-mode", "coexist", "--format", "json"]
    preview = subprocess.run(command, cwd=target, capture_output=True, text=True, encoding="utf-8", timeout=180, check=False)
    if preview.returncode != 0:
        fail("Codebase LLM Wiki 官方預檢失敗；Group 工作區尚未變更。" + _last_detail(preview.stderr or preview.stdout))
    result = parse_json_lines(preview.stdout)
    if result.get("conflicts"):
        names = ", ".join(str(item) for item in result.get("conflicts", [])[:6])
        fail(f"Group 內既有檔案與 Wiki 安裝規則衝突，請先人工檢查：{names}")
    if result.get("guard_mode") not in (None, "coexist"):
        fail("Codebase LLM Wiki 官方預檢未採 coexist 模式。")
    return result, target


def _last_detail(text: str) -> str:
    value = text.strip().splitlines()
    return f"（{value[-1][:400]}）" if value else ""


def native_wiki_apply(target: Path, framework: Path, has_wiki: bool) -> dict[str, Any]:
    installer = framework / ".agents/skills/codebase-wiki/scripts/install-framework.py"
    operation = "upgrade" if has_wiki else "install"
    command = [sys.executable, "-X", "utf8", "-B", str(installer), operation, "--target", str(target),
               "--surface", "codex", "--guard-mode", "coexist", "--apply", "--format", "json"]
    result = subprocess.run(command, cwd=target, capture_output=True, text=True, encoding="utf-8", timeout=180, check=False)
    if result.returncode != 0:
        fail("Codebase LLM Wiki 官方安裝失敗；此 Group 套件作業已回復。" + _last_detail(result.stderr or result.stdout))
    response = parse_json_lines(result.stdout)
    if response.get("applied") is not True or response.get("guard_mode") not in (None, "coexist"):
        fail("Codebase LLM Wiki 官方 installer 未確認完整套用。")
    return response


def managed_block(text: str) -> str | None:
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        if BEGIN in text or END in text:
            fail("AGENTS.md 包含不完整或重複的 GitLab Workspace managed block。")
        return None
    start = text.index(BEGIN) + len(BEGIN)
    end = text.index(END)
    if end < start:
        fail("AGENTS.md 的 GitLab Workspace managed block 順序無效。")
    body = text[start:end]
    if body.startswith("\r\n"):
        body = body[2:]
    elif body.startswith("\n"):
        body = body[1:]
    if body.endswith("\r\n"):
        body = body[:-2]
    elif body.endswith("\n"):
        body = body[:-1]
    return body


def replace_managed_block(text: str, body: str) -> str:
    old = managed_block(text)
    replacement = f"{BEGIN}\n{body.rstrip()}\n{END}"
    if old is None:
        separator = "" if not text or text.endswith(("\n", "\r")) else "\n"
        return f"{text}{separator}{replacement}\n"
    start = text.index(BEGIN)
    end = text.index(END) + len(END)
    return f"{text[:start]}{replacement}{text[end:]}"


def kit_gitignore(root: Path, skills: list[str], files: dict[str, str]) -> tuple[bytes, str, bytes | None]:
    """Merge only kit-owned paths into the workspace's existing ignore rules."""
    begin = "# BEGIN GitLab Workspace workflow kit"
    end = "# END GitLab Workspace workflow kit"
    paths = {"/.agents/skills/" + name + "/" for name in skills} | {
        "/.agents/gitlab-workspace-kit/", "/.gitlab-workspace/runtime/",
        "/.gitlab-workspace/tool-installs/",
        "/" + MARKER, "/" + INSTALL_LOCK,
    }
    if "_bmad/config.toml" in files:
        paths.add("/_bmad/config.user.toml")
    body = "\n".join(sorted(paths))
    target = assert_safe(root, ".gitignore", allow_missing=True)
    original = read_regular(target, FILE_LIMIT) if target.exists() else None
    try:
        text = (original or b"").decode("utf-8")
    except UnicodeDecodeError:
        fail(".gitignore must use UTF-8 so the installer can preserve existing rules.")
    starts = list(re.finditer(r"(?m)^(?:\ufeff)?(" + re.escape(begin) + r")\r?$", text))
    ends = list(re.finditer(r"(?m)^(" + re.escape(end) + r")\r?$", text))
    if ((starts or ends) and
            (len(starts) != 1 or len(ends) != 1 or ends[0].start() < starts[0].start())):
        fail(".gitignore contains an incomplete or duplicate GitLab Workspace block.")
    newline = "\r\n" if "\r\n" in text else "\n"
    block = begin + newline + body.replace("\n", newline) + newline + end
    if starts:
        start = starts[0].start(1)
        finish = ends[0].end(1)
        merged = text[:start] + block + text[finish:]
    else:
        separator = "" if not text or text.endswith(("\n", "\r", "\ufeff")) else newline
        merged = text + separator + block + newline
    content = merged.encode("utf-8")
    return content, digest(body.encode("utf-8")), original


def trusted_package(raw: dict[str, Any]) -> dict[str, Any]:
    """Match provenance, profile and Skills against one frozen package version."""
    if (not isinstance(raw, dict) or not isinstance(raw.get("files"), dict)
            or any(not isinstance(p, str) for p in raw["files"])):
        fail("Installed package metadata is invalid.")
    upstream = {key: {k: v for k, v in value.items() if k != "root"} for key, value in UPSTREAM.items()}
    overlays = raw.get("overlays")
    if not isinstance(overlays, dict):
        fail("Installed overlay metadata is missing.")
    observed = {key: digest(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":")).encode("utf-8")) for key, value in overlays.items()}
    selected = None
    profile_name = raw.get("profile", "group")
    if profile_name not in ("group", "repository"):
        fail("Unknown installed workflow profile.")
    profile = PROFILE_MANIFESTS.get(profile_name, {})
    if raw.get("version") == VERSION:
        mode = raw.get("bmadMode")
        if mode not in ("bundled", "external") or raw.get("local_update") is not None:
            fail("Current install record has no valid BMAD mode.")
        variant = profile if mode == "bundled" else profile["variants"]["external"]
        expected_upstream = upstream if mode == "bundled" else {key: value for key, value in upstream.items() if key != "bmad-method"}
        expected_overlays = {key: digest(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                                   separators=(",", ":")).encode("utf-8"))
                             for key, value in variant["overlays"].items()}
        overlays_valid = observed == expected_overlays
        if (raw.get("payloadSha256") == variant["payloadSha256"] and raw.get("upstream") == expected_upstream
                and overlays_valid):
            selected = {
                "files": {p: h for p, h in variant["files"].items()
                          if p.startswith(".agents/skills/") and not p.startswith(".agents/skills/codebase-wiki/")},
                "profileHashes": variant["profileHashes"], "skills": variant["skills"],
                "capabilities": variant["capabilities"], "agentBlockSha256": variant["agentBlockSha256"],
                "bmadFiles": dict(profile.get("bmadFiles", {})) if mode == "bundled" else {},
                "bmadMode": mode,
            }
    if selected is None:
        version = raw.get("version", "unknown")
        if version != VERSION:
            raise UnknownPackageIdentity(
                f"WorkflowKit {version} cannot be upgraded directly to {VERSION}. "
                "Install into a new directory and migrate user data manually."
            )
        raise UnknownPackageIdentity("Installed current profile identity differs from its reviewed BMAD mode.")
    actual = {p: h for p, h in raw.get("files", {}).items()
              if p.startswith(".agents/skills/") and not p.startswith(".agents/skills/codebase-wiki/")}
    if actual != selected["files"]:
        fail("Installed Skill hashes differ from the reviewed package.")
    if selected.get("bmadMode") == "bundled":
        if bmad_files(raw) != legacy_bmad_identity(raw, selected):
            fail("Installed bundled BMAD runtime identity differs from the reviewed package.")
    elif selected.get("bmadMode") == "external":
        if bmad_files(raw):
            fail("External BMAD mode cannot claim ownership of BMAD runtime files.")
    elif bmad_files(raw) != legacy_bmad_identity(raw, selected):
        fail("Installed legacy BMAD marker identity differs from the reviewed package")
    return selected


def trusted_skill_files(raw: dict[str, Any]) -> dict[str, str]:
    return trusted_package(raw)["files"]




def bmad_files(raw: dict[str, Any] | None) -> dict[str, str]:
    return {p: h for p, h in (raw or {}).get('files', {}).items() if p.startswith('_bmad/')}








WIKI_INSTALLED_VERSION_SHA256 = '179a5390966e85c2071a87c1b31de13df67460665196f6529f8c4986842f81e5'


def bmad_skill_name(value: str) -> bool:
    name = value.casefold()
    return name == "bmad" or name.startswith(("bmad-", "bmod-"))


def external_bmad_path(value: str) -> bool:
    """Return whether a path belongs to BMAD runtime or an installed BMAD Skill."""
    parts = str(value).replace('\\', '/').casefold().split('/')
    if parts[0] == '_bmad':
        return True
    return len(parts) >= 3 and parts[1] == 'skills' and bmad_skill_name(parts[2])


def bmad_output_path(value: str) -> bool:
    parts = str(value).replace('\\', '/').casefold().split('/')
    return parts[0] == "_bmad-output"


def reject_bmad_operations(operations: list[dict[str, Any]]) -> None:
    if any(isinstance(operation, dict) and (external_bmad_path(operation.get('path', ''))
           or bmad_output_path(operation.get('path', '')))
           for operation in operations):
        fail('This legacy transaction contains BMAD operations. Preserve its journal and use its original installer to resolve it before updating the kit.')


def legacy_bmad_identity(raw: dict[str, Any], reviewed: dict[str, Any]) -> dict[str, str]:
    """Authenticate historical marker bytes without inspecting external BMAD files."""
    expected = dict(reviewed.get('bmadFiles', {}))
    if not expected:
        return expected
    installed_root = raw.get('installedRoot')
    if not isinstance(installed_root, str) or not Path(installed_root).is_absolute():
        fail('Installed legacy BMAD root identity is missing')
    text = reviewed.get('bmadConfigTemplate', BMAD_CONFIG_TEMPLATE)
    manifest_template = reviewed.get('bmadFilesManifestTemplate', BMAD_FILES_MANIFEST_TEMPLATE)
    if manifest_template is None:
        config = configured_bmad_config(text, Path(installed_root).name, raw.get("profile", "group"))
        expected["_bmad/config.toml"] = digest(config)
        return expected
    start = text.index('[core]') + len('[core]')
    end = text.find('\n[', start)
    end = len(text) if end < 0 else end
    block = re.sub(r'(?m)^project_name\s*=.*$', lambda _: 'project_name = ' + json.dumps(Path(installed_root).name, ensure_ascii=False), text[start:end])
    config = (text[:start] + block + text[end:]).encode('utf-8')
    reader = csv.DictReader(io.StringIO(manifest_template))
    rows = list(reader)
    for row in rows:
        if row['path'] == 'config.toml':
            row['hash'] = digest(config)
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=reader.fieldnames, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    expected.update({'_bmad/config.toml': digest(config), '_bmad/_config/files-manifest.csv': digest(output.getvalue().encode('utf-8'))})
    return expected


def verify_installed(root: Path, raw: dict[str, Any]) -> dict[str, Any]:
    if (not isinstance(raw, dict) or raw.get("schema") != "gitlab-workspace-kit-installed/v1" or raw.get("package") != PACKAGE
            or raw.get("workspaceContract") not in (1, WORKSPACE_CONTRACT)):
        fail("Group 組合包安裝紀錄契約無效。")
    version = raw.get("version")
    source = raw.get("source")
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version) or source not in ("gitea", "github", "bundled"):
        fail("Group 組合包安裝紀錄版本或來源無效。")
    upstream = raw.get("upstream")
    if not isinstance(upstream, dict) or not upstream or any(
            not isinstance(item, dict) or not isinstance(item.get("version"), str) or not item["version"]
            for item in upstream.values()):
        fail("Installed upstream manifest is missing or invalid.")
    overlays = raw.get("overlays")
    if not isinstance(overlays, dict) or any(not isinstance(overlay, dict) for overlay in overlays.values()):
        fail("Installed overlay manifest is missing or invalid.")
    if raw.get("workspaceContract") == WORKSPACE_CONTRACT:
        if not isinstance(raw.get("payloadSha256"), str) or not re.fullmatch(r"[a-f0-9]{64}", raw["payloadSha256"]):
            fail("Installed final payload digest is invalid.")
    files = raw.get("files")
    if not isinstance(files, dict) or not files or any(not isinstance(p, str) for p in files):
        fail("Group 組合包缺少安裝檔案摘要。")
    managed_files = {}
    for relative, expected_digest in files.items():
        if bmad_output_path(relative):
            if raw.get("bmadMode") is None:
                continue  # Historical packages could record BMAD outputs as CLI-owned files.
            fail("Current WorkflowKit manifests cannot claim BMAD output ownership.")
        if external_bmad_path(relative) and raw.get("bmadMode") != "bundled":
            continue
        safe = safe_relative(relative)
        if not isinstance(expected_digest, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_digest):
            fail("Group 組合包安裝摘要格式無效。")
        managed_files[safe] = expected_digest
    try:
        trusted = trusted_package(raw)
    except UnknownPackageIdentity:
        # Distinguish an unfrozen package from invalid paths before suggesting another verifier.
        for relative in managed_files:
            assert_regular_file(assert_safe(root, relative), FILE_LIMIT)
        raise
    wiki_prefix = ".agents/skills/codebase-wiki/"
    wiki_expected = {p: h for p, h in PROFILE_MANIFESTS["repository"]["files"].items() if p.startswith(wiki_prefix)}
    if raw.get("profile", "group") == "group":
        wiki_expected[wiki_prefix + "VERSION"] = WIKI_INSTALLED_VERSION_SHA256
        overlay = raw["overlays"].get("codebase-wiki", {"added": {}, "replaced": {}})
        wiki_expected.update(overlay["added"])
        wiki_expected.update({p: value["overlay_sha256"] for p, value in overlay["replaced"].items()})
    wiki_actual = {p: h for p, h in raw["files"].items() if p.startswith(wiki_prefix) and p != wiki_prefix + "install-state.json"}
    if wiki_actual != wiki_expected:
        fail("Installed Wiki hashes differ from the verified profile.")
    expected_capabilities = installed_capabilities(raw)
    if raw.get("capabilities") is not None and raw["capabilities"] != expected_capabilities:
        fail("Installed capabilities differ from the verified profile.")
    for name, expected_hash in trusted["profileHashes"].items():
        if raw["files"].get(".agents/gitlab-workspace-kit/" + name) != expected_hash:
            fail("Installed Group profile differs from the reviewed package.")
    extension_expected = KIT_EXTENSION_FILES
    actual_extensions = {p: h for p, h in raw["files"].items()
                         if p in (".agents/gitlab-workspace-kit/run.py", ".agents/gitlab-workspace-kit/review_launch.py",
                                  ".agents/gitlab-workspace-kit/runner-capabilities.json")
                         or p.startswith((".agents/gitlab-workspace-kit/scripts/", ".agents/gitlab-workspace-kit/references/"))}
    if actual_extensions != extension_expected:
        fail("Installed kit extensions differ from the reviewed package.")
    # Authenticate complete managed helper directories before replacing the kit,
    # including helpers retired by this update. Preserve unknown local additions.
    scripts_prefix = ".agents/gitlab-workspace-kit/scripts/"
    helper_directories = {scripts_prefix + name[len(scripts_prefix):].split("/", 1)[0]
                          for name in extension_expected
                          if name.startswith(scripts_prefix) and "/" in name[len(scripts_prefix):]}
    for directory in sorted(helper_directories):
        prefix = directory + "/"
        expected = {name[len(prefix):]: value for name, value in extension_expected.items() if name.startswith(prefix)}
        if hash_tree(root, assert_safe(root, directory)) != expected:
            fail("Installed managed helper contains modified or unowned files; preserving it for repair.")
    for relative, expected_digest in managed_files.items():
        path = assert_safe(root, relative)
        if path.is_dir():
            fail(f"套件管理檔案不應是資料夾：{relative}")
        if digest(read_regular(path, FILE_LIMIT)) != expected_digest:
            fail(f"已安裝的組合包檔案有本機修改，請先保存並檢查：{relative}")
    if raw.get("bmadMode") == "bundled":
        for skill_name in (name for name in raw.get("skills", []) if bmad_skill_name(name)):
            prefix = f".agents/skills/{skill_name}/"
            expected_tree = {name[len(prefix):]: value for name, value in raw["files"].items() if name.startswith(prefix)}
            actual_tree = hash_tree(root, assert_safe(root, prefix[:-1]))
            if not expected_tree or actual_tree != expected_tree:
                fail(f"Bundled BMAD Skill contains modified or unowned files; preserving it: {skill_name}")
    expected_skills = raw.get("skills")
    if expected_skills != trusted["skills"]:
        fail("Group 組合包安裝記錄的 Skills 與受信任版本不一致。")
    if raw.get("agentBlockSha256") != trusted["agentBlockSha256"]:
        fail("Installed Group instructions differ from the reviewed package.")
    agent_path = assert_safe(root, "AGENTS.md", allow_missing=True)
    if agent_path.exists():
        body = managed_block(read_regular(agent_path, FILE_LIMIT).decode("utf-8"))
        if body is None or digest(body.encode("utf-8")) != raw.get("agentBlockSha256"):
            fail("AGENTS.md 的組合包管理區塊已變更，請先保存並檢查。")
    else:
        fail("Group 組合包的 AGENTS.md 管理區塊遺失。")
    wiki_state = assert_safe(root, ".agents/skills/codebase-wiki/install-state.json")
    if digest(read_regular(wiki_state)) != raw.get("wikiInstallStateSha256"):
        fail("Codebase LLM Wiki 官方安裝記錄已變更，請先檢查。")
    _verify_native_wiki_state(root, wiki_state)
    return raw


def wiki_config_baseline(root: Path) -> dict[str, bytes | None]:
    result = {}
    for relative in WIKI_CONFIG_FILES:
        path = assert_safe(root, relative, allow_missing=True)
        result[relative] = read_regular(path, FILE_LIMIT) if path.exists() else None
    return result


def _toml_key_path(key: str) -> tuple[str, ...]:
    parsed = tomllib.loads(key + " = true")
    path = []
    while isinstance(parsed, dict) and len(parsed) == 1:
        name, parsed = next(iter(parsed.items()))
        path.append(name)
    if parsed is not True:
        raise ValueError("Invalid TOML assignment key.")
    return tuple(path)


def _toml_statements(text: str) -> list[tuple[int, int, tuple[str, ...], bool, str]]:
    """Locate complete TOML statements, respecting strings, comments and arrays."""
    spans = []
    start = index = depth = 0
    quote = ""
    comment = False
    while index < len(text):
        char = text[index]
        if comment:
            if char == "\n":
                comment = False
            else:
                index += 1
                continue
        elif quote:
            if quote.startswith('"') and char == "\\":
                index += 2
                continue
            if text.startswith(quote, index):
                index += len(quote)
                quote = ""
                continue
            index += 1
            continue
        elif char == "#":
            comment = True
        elif char in ('"', "'"):
            quote = char * 3 if text.startswith(char * 3, index) else char
            index += len(quote)
            continue
        elif char in "[{":
            depth += 1
        elif char in "]}":
            depth -= 1
        if char == "\n" and depth == 0:
            spans.append((start, index + 1))
            start = index + 1
        index += 1
    if start < len(text):
        spans.append((start, len(text)))
    table = ()
    statements = []
    for start, end in spans:
        source = text[start:end].strip()
        if not source or source.startswith("#"):
            continue
        header = re.fullmatch(r"\[\[?(.+?)\]\]?\s*(?:#.*)?", source)
        if header:
            table = _toml_key_path(header[1])
            statements.append((start, end, table, True, ""))
            continue
        quote = ""
        for index, char in enumerate(source):
            if char in ('"', "'") and (index == 0 or source[index - 1] != "\\"):
                quote = "" if quote == char else char if not quote else quote
            elif char == "=" and not quote:
                key = source[:index].strip()
                statements.append((start, end, table + _toml_key_path(key), False, key))
                break
    return statements


def _toml_literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, list):
        return "[" + ", ".join(_toml_literal(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(json.dumps(key, ensure_ascii=False) + " = " + _toml_literal(item)
                                  for key, item in value.items()) + " }"
    raise ValueError("Unsupported TOML setting value.")


def _merge_wiki_toml(text: str, reference: dict[str, Any]) -> str:
    text = text.removeprefix("\ufeff")
    newline = "\r\n" if "\r\n" in text else "\n"
    for table, values in reference.items():
        for key, value in values.items():
            parsed = tomllib.loads(text)
            if table in parsed and not isinstance(parsed[table], dict):
                raise ValueError("Wiki TOML table conflicts with a project setting: " + table)
            if (isinstance(parsed.get(table), dict) and type(parsed[table].get(key)) is type(value)
                    and parsed[table].get(key) == value):
                continue
            target = (table, key)
            statements = _toml_statements(text)
            assignment = next((item for item in statements if not item[3] and target[:len(item[2])] == item[2]), None)
            if assignment:
                start, end, path, _, source_key = assignment
                replacement = value
                if path != target:
                    replacement = dict(parsed[table])
                    replacement[key] = value
                text = text[:start] + source_key + " = " + _toml_literal(replacement) + newline + text[end:]
            else:
                header = next((item for item in statements if item[3] and item[2] == (table,)), None)
                position = header[1] if header else 0
                source_key = json.dumps(key) if header else json.dumps(table) + "." + json.dumps(key)
                prefix = newline if position and not text[:position].endswith("\n") else ""
                text = text[:position] + prefix + source_key + " = " + _toml_literal(value) + newline + text[position:]
            actual = tomllib.loads(text).get(table, {}).get(key)
            if type(actual) is not type(value) or actual != value:
                raise ValueError("Wiki TOML merge did not produce the required setting.")
    return text


def _wiki_hooks(raw: bytes) -> dict[str, Any]:
    value = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(value, dict) or not isinstance(value.get("hooks", {}), dict):
        raise ValueError("Codex Hooks must be an object with an event map.")
    value.setdefault("hooks", {})
    if any(not isinstance(groups, list) or any(not isinstance(group, dict) for group in groups)
           for groups in value["hooks"].values()):
        raise ValueError("Codex Hook events must contain handler groups.")
    return value


def verify_wiki_config(relative: str, raw: bytes | None) -> bool:
    reference = WIKI_CONFIG_FILES.get(relative, "").encode("utf-8")
    if raw is None or not reference:
        return False
    try:
        if relative.endswith(".toml"):
            expected = tomllib.loads(reference.decode("utf-8"))
            actual = tomllib.loads(raw.decode("utf-8-sig"))
            return all(isinstance(actual.get(table), dict) and type(actual[table].get(key)) is type(value)
                       and actual[table].get(key) == value
                       for table, values in expected.items() for key, value in values.items())
        expected = _wiki_hooks(reference)["hooks"]
        actual = _wiki_hooks(raw)["hooks"]
        return all(actual.get(event, []).count(group) == 1 for event, groups in expected.items() for group in groups)
    except (UnicodeError, ValueError, TypeError, AttributeError):
        return False


def compose_wiki_config(baseline: dict[str, bytes | None], target: Path) -> None:
    """Apply Wiki-owned defaults while preserving unrelated project settings."""
    for relative, original in baseline.items():
        path = assert_safe(target, relative)
        reference = read_regular(path)
        if original is None or original == reference:
            continue
        if relative.endswith(".toml"):
            text = _merge_wiki_toml(original.decode("utf-8-sig"), tomllib.loads(reference.decode("utf-8")))
            path.write_bytes(text.encode("utf-8"))
        else:
            hooks = _wiki_hooks(original)
            for event, groups in _wiki_hooks(reference)["hooks"].items():
                current = hooks["hooks"].setdefault(event, [])
                for group in groups:
                    if group not in current:
                        current.append(group)
            path.write_bytes((json.dumps(hooks, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def _verify_native_wiki_state(root: Path, path: Path) -> None:
    try:
        state = json.loads(read_regular(path).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        fail("Codebase LLM Wiki 官方安裝記錄格式無效。")
    files = state.get("files") if isinstance(state, dict) else None
    if not isinstance(files, dict) or state.get("guard_mode") != "coexist" or state.get("surface") != "codex":
        fail("Codebase LLM Wiki 官方安裝記錄缺少 Codex coexist surface。")
    baseline = wiki_config_baseline(root)
    for relative, record in files.items():
        if not isinstance(record, dict) or not isinstance(record.get("sha256"), str):
            fail("Codebase LLM Wiki 官方安裝檔案清單無效。")
        if relative == "wiki" or relative.startswith("wiki/"):
            continue
        target = assert_safe(root, safe_relative(relative))
        if record.get("kind") == "managed_block" and relative == "AGENTS.md":
            content = read_regular(target, FILE_LIMIT).decode("utf-8")
            start = content.find(WIKI_BEGIN)
            end = content.find(WIKI_END)
            if start < 0 or end < start:
                fail("Codebase LLM Wiki AGENTS.md 管理區塊遺失。")
            body = content[start + len(WIKI_BEGIN):end]
            if body.startswith("\r\n"):
                body = body[2:]
            elif body.startswith("\n"):
                body = body[1:]
            actual = digest(body.encode("utf-8"))
        else:
            actual = digest(baseline[relative] or b"") if relative in baseline else digest(read_regular(target))
        if actual != record["sha256"].lower() and not (relative in baseline and
                verify_wiki_config(relative, baseline[relative])):
            fail(f"Codebase LLM Wiki 安裝檔案有本機修改，請先檢查：{relative}")


def legacy_paths(root: Path, *, include_installed: bool) -> list[str]:
    found = []
    for marker in LEGACY_MARKERS:
        path = assert_safe(root, marker, allow_missing=True)
        if path.exists():
            found.append(marker)
    skills = assert_safe(root, ".agents/skills", allow_missing=True)
    if skills.is_dir():
        for child in skills.iterdir():
            name = child.name.casefold()
            if name == "gitlab-workspace-kit":
                continue
            if name in ("codebase-wiki", "merge-reviewer", "release-reviewer", "security-reviewer"):
                if child.is_symlink() or _is_reparse_point(child, child.lstat()):
                    found.append(child.relative_to(root).as_posix())
                elif include_installed:
                    found.append(child.relative_to(root).as_posix())
    agents = assert_safe(root, "AGENTS.md", allow_missing=True)
    if agents.exists() and include_installed:
        text = read_regular(agents, FILE_LIMIT).decode("utf-8", errors="replace")
        if WIKI_BEGIN in text:
            found.append("AGENTS.md: codebase-wiki:managed block")
    return sorted(set(found))


def ensure_no_legacy(root: Path, has_kit: bool) -> None:
    if root.joinpath(".gitlab-workspace/.tool-installs.lock").exists():
        fail("偵測到另一項 GitLab Workspace 工具安裝。請等候該作業結束後重試。")
    old = legacy_paths(root, include_installed=not has_kit)
    if old:
        fail("偵測到舊版分開安裝或 Skill 本機修改；請依 workflow-kit 的 legacy-cleanup.md 人工清理列出的工具檔案。請保留 wiki/、docs/work/、review-reports/、其他個人資料及其他 Skills。路徑：" + ", ".join(old[:16]))














def _safe_copy_known(source: Path, destination: Path, root: Path) -> None:
    relative = destination.relative_to(root).as_posix()
    assert_safe(root, relative, allow_missing=True)
    if source.is_symlink() or not source.is_file():
        fail(f"安裝暫存檔無效：{source.name}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def prepare_native_wiki(root: Path, stage: Path, entries: dict[str, bytes], has_wiki: bool) -> tuple[dict[str, Any], Path]:
    framework = stage / ROOT / "framework"
    target = stage / "native-target"
    target.mkdir()
    current_agents = assert_safe(root, "AGENTS.md", allow_missing=True)
    if current_agents.exists():
        _safe_copy_known(current_agents, target / "AGENTS.md", stage)
    baseline = wiki_config_baseline(root)
    for relative in ("Codex.md", ".codex/config.toml", ".codex/hooks.json"):
        current = assert_safe(root, relative, allow_missing=True)
        if current.exists():
            if relative in baseline:
                continue  # The coexistence layer merges these after native installation.
            else:
                _safe_copy_known(current, target / relative, stage)
    current_wiki_skill = assert_safe(root, ".agents/skills/codebase-wiki", allow_missing=True)
    if current_wiki_skill.exists():
        copy_safe_tree(current_wiki_skill, target / ".agents/skills/codebase-wiki")
        state_path = target / ".agents/skills/codebase-wiki/install-state.json"
        state = json.loads(read_regular(state_path).decode("utf-8"))
        for relative in baseline:
            state["files"].pop(relative, None)
        _atomic_json(state_path, state)
    installer = framework / ".agents/skills/codebase-wiki/scripts/install-framework.py"
    if not installer.is_file():
        fail("組合包缺少固定版 Codebase LLM Wiki installer。")
    action = "upgrade" if has_wiki else "install"
    command = [sys.executable, "-X", "utf8", "-B", str(installer), action, "--target", str(target),
               "--surface", "codex", "--guard-mode", "coexist", "--format", "json"]
    subprocess_cwd = Path(sys.executable).resolve().parent
    result = subprocess.run(command, cwd=subprocess_cwd, capture_output=True, text=True, encoding="utf-8", timeout=180, check=False)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip().splitlines()
        fail("Codebase LLM Wiki 官方預檢失敗；Group 尚未變更。" + (f"（{detail[-1][:400]}）" if detail else ""))
    preview = parse_json_lines(result.stdout)
    if preview.get("conflicts"):
        conflicts = ", ".join(str(item) for item in preview["conflicts"][:8])
        fail(f"Wiki 預檢發現需要先人工處理的既有檔案衝突：{conflicts}")
    if preview.get("guard_mode") not in (None, "coexist"):
        fail("Wiki 預檢未採用 coexist 模式。")
    result = subprocess.run(command + ["--apply"], cwd=subprocess_cwd, capture_output=True, text=True, encoding="utf-8", timeout=180, check=False)
    if result.returncode:
        detail = (result.stderr or result.stdout).strip().splitlines()
        fail("Codebase LLM Wiki 官方安裝失敗；組合包檔案尚未套用。" + (f"（{detail[-1][:400]}）" if detail else ""))
    applied = parse_json_lines(result.stdout)
    if applied.get("applied") is not True or applied.get("guard_mode") not in (None, "coexist"):
        fail("Codebase LLM Wiki 官方 installer 未確認完整安裝。")
    compose_wiki_config(baseline, target)
    return applied, target


def _apply_wiki_overlay(candidate: Path, payload: dict[str, bytes], overlay: dict[str, Any], profile: str = "group") -> str:
    """Apply the declared Wiki overlay after native installation and sync Wiki ownership state."""
    paths: set[str] = set()
    for key in ("added", "replaced"):
        values = overlay.get(key)
        if not isinstance(values, dict):
            fail("Wiki overlay file map is invalid.")
        paths.update(values)
    skill_prefix = ".agents/skills/codebase-wiki/"
    state_path = candidate / ".agents/skills/codebase-wiki/install-state.json"
    try:
        state = json.loads(read_regular(state_path).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        fail("Wiki install state is unreadable before overlay application.")
    state_files = state.get("files") if isinstance(state, dict) else None
    if not isinstance(state_files, dict):
        fail("Wiki install state has no file map.")
    if profile == "repository":
        paths = {relative for relative in payload if relative.startswith(skill_prefix)}
        skill = candidate / ".agents/skills/codebase-wiki"
        for target in sorted(skill.rglob("*"), reverse=True):
            relative = target.relative_to(candidate).as_posix()
            if target.is_file() and relative not in paths and target.name != "install-state.json":
                target.unlink()
                state_files.pop(relative, None)
            elif target.is_dir() and not any(target.iterdir()):
                target.rmdir()
    for relative in sorted(paths):
        if not relative.startswith(skill_prefix) or relative not in payload:
            fail(f"Wiki overlay file is outside the Wiki Skill or missing from payload: {relative}")
        target = candidate / safe_relative(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload[relative])
        previous = state_files.get(relative)
        kind = previous.get("kind") if isinstance(previous, dict) else "file"
        state_files[relative] = {"kind": kind if kind in ("file", "managed_block") else "file",
                                 "sha256": digest(payload[relative])}
    state_bytes = (json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    state_path.write_bytes(state_bytes)
    _verify_native_wiki_state(candidate, state_path)
    return digest(state_bytes)


def _copy_extracted_payload(payload: dict[str, bytes], destination: Path) -> None:
    for relative, content in sorted(payload.items()):
        safe = safe_relative(relative)
        target = destination.joinpath(*safe.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _remove_owned(path: Path) -> None:
    if not path.exists() and not path.is_symlink():
        return
    if path.is_symlink() or _is_reparse_point(path, path.lstat()):
        fail("回復遇到 symbolic link；已停止以保留使用者檔案。")
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


# Legacy recovery only. A v1 installation can be interrupted before the package commit.
BA_PENDING_SCHEMA = "gitlab-workspace-kit-transaction/v2"
BA_RUNTIME = ".gitlab-workspace/runtime/ba-verification"


def _ba_owner(root: Path, stage: Path) -> dict[str, str]:
    return {"package": PACKAGE, "group_root": str(root), "transaction": stage.name}


def _pending_ba_environment(root: Path, stage: Path, journal: dict[str, Any]) -> Path | None:
    if journal["schema"] != BA_PENDING_SCHEMA or "baEnvironment" not in journal:
        return None
    if journal["baEnvironment"] != stage.name or not re.fullmatch(r"kit-[0-9a-f]{32}", stage.name):
        fail("BA 交易的環境歸屬無效，已保留檔案。")
    environment = assert_safe(root, f"{BA_RUNTIME}/.venv/{stage.name}", allow_missing=True)
    if not environment.exists():
        return None
    owner = assert_safe(environment, ".workflow-kit-owner.json")
    if json.loads(read_regular(owner, 8192)) != _ba_owner(root, stage):
        fail("BA 環境歸屬不符，已保留檔案。")
    return environment


def _clean_pending_ba_environment(stage: Path, environment: Path | None, journal: dict[str, Any]) -> None:
    if journal["schema"] != BA_PENDING_SCHEMA or "baEnvironment" not in journal:
        return
    detached = stage_path(assert_safe(stage, "ba-recovery", allow_missing=True))
    if environment is not None:
        if detached.exists():
            fail("BA 回復暫存位置已存在，已保留檔案。")
        os.rename(stage_path(environment), detached)
    # After detaching, a retry relies on the transaction, even after the stamp is gone.
    _remove_owned(detached)


def _restore_pending(root: Path, stage: Path, journal: dict[str, Any]) -> None:
    if journal["schema"] == BA_PENDING_SCHEMA and journal.get("phase") == "provisioning-ba":
        _clean_pending_ba_environment(stage, _pending_ba_environment(root, stage, journal), journal)
        shutil.rmtree(stage)
        return
    validate_pending_recovery(root, stage, journal)
    _recover_transaction(root, stage, journal)


def _restore_agent_block(root: Path, record: dict[str, Any]) -> None:
    target = assert_safe(root, "AGENTS.md", allow_missing=True)
    if not target.exists():
        if record.get("hadPrevious"):
            fail("回復時找不到原本的 AGENTS.md；暫存內容保留供檢查。")
        return
    text = read_regular(target, FILE_LIMIT).decode("utf-8")
    current = managed_block(text)
    expected = record.get("newBlock")
    old = record.get("oldBlock")
    if current is None:
        if expected is None:
            return
        fail("回復時 AGENTS.md 的 managed block 遺失。")
    if digest(current.encode("utf-8")) != record.get("newBlockSha256"):
        fail("回復遇到修改過的 AGENTS.md managed block；保留檔案與交易暫存供檢查。")
    begin = text.index(BEGIN)
    end = text.index(END) + len(END)
    if old is None:
        restored = text[:begin] + text[end:]
        if not record.get("hadPrevious") and not restored.strip():
            target.unlink()
        else:
            target.write_text(restored, encoding="utf-8", newline="")
    else:
        target.write_text(replace_managed_block(text, old), encoding="utf-8", newline="")


def _recover_transaction(root: Path, stage: Path, journal: dict[str, Any]) -> None:
    environment = _pending_ba_environment(root, stage, journal)
    operations = journal.get("operations")
    if not isinstance(operations, list):
        fail("待回復套件交易紀錄無效；暫存檔已保留。")
    installed = journal.get("installed_manifest")
    previous = journal.get("previous_manifest")
    if not isinstance(installed, dict):
        fail("Recovery transaction has no installed manifest.")
    if installed.get("bmadMode") is None:
        reject_bmad_operations(operations)
    allowed = transaction_paths(installed, previous)
    if any(not isinstance(operation, dict) or operation.get("path") not in allowed for operation in operations):
        fail("Recovery transaction path is outside the selected profile ownership.")
    journal["phase"] = "recovering"
    _atomic_json(stage / "transaction.json", journal)
    for operation in reversed(operations):
        if not isinstance(operation, dict) or operation.get("kind") not in ("path", "agent-block"):
            fail("待回復套件交易項目無效；暫存檔已保留。")
        if operation["kind"] == "agent-block":
            _restore_agent_block(root, operation)
            continue
        relative = safe_relative(str(operation.get("path", "")))
        target = assert_safe(root, relative, allow_missing=True)
        backup = assert_safe(stage, safe_relative(str(operation.get("backup", ""))), allow_missing=True)
        new_digest = operation.get("newSha256")
        had_previous = operation.get("hadPrevious") is True
        if backup.exists():
            if operation.get("delete") and target.exists():
                fail(f"Recovery found a recreated retired path; preserving it: {relative.as_posix()}")
            if target.exists() and new_digest and _action_hash(target) not in {new_digest, operation.get("expectedPreviousSha256")}:
                fail(f"Recovery found a changed managed path; preserving it and the transaction files: {relative.as_posix()}")
            _remove_owned(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(backup, target)
        elif not had_previous:
            incoming = assert_safe(stage, safe_relative(str(operation.get("incoming", ""))), allow_missing=True)
            if target.exists() and not incoming.exists():
                if target.is_dir():
                    if digest_tree(target) != new_digest:
                        fail(f"回復遇到已修改的套件路徑；保留檔案：{relative.as_posix()}")
                elif digest(read_regular(target, FILE_LIMIT)) != new_digest:
                    fail(f"回復遇到已修改的套件檔案；保留檔案：{relative.as_posix()}")
                _remove_owned(target)
        elif target.exists() and operation.get("kind") == "path":
            continue
    _clean_pending_ba_environment(stage, environment, journal)
    shutil.rmtree(stage, ignore_errors=False)


def digest_tree(path: Path) -> str:
    files = hash_tree(path.parent, path)
    return digest(json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def managed_skills() -> set[str]:
    return {safe_relative(p).parts[2] for p in CURRENT_SKILL_FILES} | {"codebase-wiki"}


def transaction_paths(installed: dict[str, Any] | None = None,
                      previous: dict[str, Any] | None = None) -> set[str]:
    names = set(installed["skills"]) if installed else managed_skills()
    if previous:
        names.update(previous["skills"])
    allowed = {".agents/skills/" + name for name in names
               if not bmad_skill_name(name) or
               (installed or {}).get("bmadMode") == "bundled" or (previous or {}).get("bmadMode") == "bundled"}
    if installed and installed.get("bmadMode") == "bundled":
        allowed.update(bmad_files(installed))
    if previous and previous.get("bmadMode") == "bundled":
        allowed.update(bmad_files(previous))
    return allowed | {
        ".agents/gitlab-workspace-kit", "Codex.md", ".codex/config.toml", ".codex/hooks.json",
        "AGENTS.md", "wiki", MARKER,
    } | ({".gitignore"} if (installed or {}).get("gitignoreBlockSha256") else set())


def retired_paths(installed: dict[str, Any], previous: dict[str, Any] | None) -> set[str]:
    previous = previous or {}
    skills = set(previous.get("skills", [])) - set(installed["skills"])
    bundled = previous.get("bmadMode") == installed.get("bmadMode") == "bundled"
    paths = {".agents/skills/" + name for name in skills if bundled or not bmad_skill_name(name)}
    if bundled:
        paths.update(bmad_files(previous).keys() - bmad_files(installed).keys())
    return paths


def retired_path_digest(previous: dict[str, Any], path: str) -> str:
    files = previous["files"]
    if path.startswith("_bmad/"):
        return files[path]
    prefix = path + "/"
    tree = {name[len(prefix):]: value for name, value in files.items() if name.startswith(prefix)}
    return digest(json.dumps(tree, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def validate_pending_recovery(root: Path, stage: Path, journal: dict[str, Any]) -> None:
    """Validate every interrupted operation before restoring any managed path."""
    installed = journal.get("installed_manifest")
    if (not isinstance(installed, dict) or journal.get("payloadSha256") != installed.get("payloadSha256")
            or journal.get("phase") not in ("prepared", "applying", "recovering")):
        fail("Pending transaction payload or phase differs.")
    trusted_skill_files(installed)
    if journal.get("previous_manifest") is not None:
        trusted_skill_files(journal["previous_manifest"])
    allowed = transaction_paths(installed, journal.get("previous_manifest"))
    previous = journal.get("previous_manifest")
    retired = retired_paths(installed, previous)
    operations = journal.get("operations")
    if not isinstance(operations, list) or not operations:
        fail("Pending transaction operations missing.")
    if installed.get("bmadMode") != "bundled":
        reject_bmad_operations(operations)
    paths, backups = set(), set()
    for operation in operations:
        if not isinstance(operation, dict) or operation.get("kind") != "path":
            fail("Invalid pending transaction operation.")
        path, backup_name = operation.get("path"), operation.get("backup")
        if (not isinstance(path, str) or safe_relative(path).as_posix() != path
                or path not in allowed or path in paths
                or not isinstance(backup_name, str) or not re.fullmatch(r"backups/[0-9]{5}", backup_name)
                or backup_name in backups or operation.get("incoming") != "incoming/" + path):
            fail("Pending transaction path or backup identity differs.")
        paths.add(path)
        backups.add(backup_name)
        if (type(operation.get("hadPrevious")) is not bool
                or operation.get("expectedPreviousPresent") != operation["hadPrevious"]):
            fail("Pending transaction before-image identity differs.")
        target = assert_safe(root, path, allow_missing=True)
        backup = assert_safe(stage, backup_name, allow_missing=True)
        incoming = assert_safe(stage, "incoming/" + path, allow_missing=True)
        deleting = operation.get("delete", False)
        if type(deleting) is not bool or deleting and (
                path not in retired or operation.get("newSha256") is not None
                or not operation["hadPrevious"] or incoming.exists()
                or operation.get("expectedPreviousSha256") != retired_path_digest(previous, path)):
            fail("Pending transaction retirement identity differs.")
        if incoming.exists() and _action_hash(incoming) != operation.get("newSha256"):
            fail("Pending transaction incoming bytes changed.")
        if not deleting and external_bmad_path(path) and installed.get("bmadMode") == "bundled":
            if path.startswith("_bmad/"):
                expected_new = installed.get("files", {}).get(path)
            else:
                prefix = path + "/"
                tree = {name[len(prefix):]: value for name, value in installed.get("files", {}).items()
                        if name.startswith(prefix)}
                expected_new = digest(json.dumps(tree, ensure_ascii=False, sort_keys=True,
                                                 separators=(",", ":")).encode("utf-8")) if tree else None
            if expected_new is None or operation.get("newSha256") != expected_new:
                fail("Pending bundled BMAD operation differs from the trusted file inventory.")
        if backup.exists():
            if not operation["hadPrevious"] or _action_hash(backup) != operation.get("expectedPreviousSha256"):
                fail("Pending transaction before-image changed.")
            if target.exists() and (deleting or _action_hash(target) not in {operation.get("newSha256")}):
                fail("Pending transaction target changed; preserving all files.")
        elif operation["hadPrevious"]:
            if (not target.exists() or _action_hash(target) != operation.get("expectedPreviousSha256")
                    or (not deleting and not incoming.exists() and journal.get("phase") != "recovering")):
                fail("Pending transaction original path changed or is missing.")
        elif target.exists() and (incoming.exists() or _action_hash(target) != operation.get("newSha256")):
            fail("Pending transaction new path changed; preserving all files.")
    if not (allowed - {"wiki"}).issubset(paths):
        fail("Pending transaction omits a bundle-managed path.")


def recover_incomplete(root: Path) -> None:
    _recover_incomplete_locked(root)


def _recover_incomplete_locked(root: Path) -> None:
    stage_parent = assert_safe(root, ".gitlab-workspace/tool-installs", allow_missing=True)
    if not stage_parent.exists():
        return
    if not stage_parent.is_dir():
        fail("套件安裝暫存路徑不是資料夾。")
    for stage in sorted(stage_parent.iterdir(), key=lambda item: item.name):
        stage = stage_path(stage)
        if not stage.name.startswith("kit-"):
            continue
        if stage.is_symlink() or _is_reparse_point(stage, stage.lstat()) or not stage.is_dir():
            fail("找到不安全的套件安裝暫存路徑；請人工檢查。")
        if not re.fullmatch(r"kit-[0-9a-f]{32}", stage.name):
            fail("Unrecognized transaction directory; preserving it.")
        owner = json.loads(read_regular(assert_safe(stage, "owner.json")).decode("utf-8"))
        if owner != {"package": PACKAGE, "group_root": str(root)}:
            fail("Transaction owner differs; preserving it.")
        journal_path = stage / "transaction.json"
        if not journal_path.exists():
            shutil.rmtree(stage)
            continue
        try:
            journal = json.loads(read_regular(journal_path).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            fail("找到無法讀取的套件回復紀錄；暫存檔已保留供檢查。")
        if (journal.get("schema") not in ("gitlab-workspace-kit-transaction/v1", BA_PENDING_SCHEMA)
                or journal.get("group_root") != str(root)
                or journal.get("id") != stage.name):
            fail("套件回復紀錄的 Group 身分不符；暫存檔已保留。")
        if journal.get("phase") == "committed":
            if journal["schema"] == BA_PENDING_SCHEMA:
                fail("BA 交易提交紀錄契約無效。")
            continue  # Completed transactions retain their verified before-images for explicit rollback.
        else:
            _restore_pending(root, stage, journal)


def digest_payload_tree(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for current, dirs, files in os.walk(path, followlinks=False):
        base = Path(current)
        for name in list(dirs):
            child = base / name
            if child.is_symlink() or _is_reparse_point(child, child.lstat()):
                fail("套件 payload 含有 symbolic link 或 junction。")
        for name in files:
            child = base / name
            if child.is_symlink() or not child.is_file() or _is_reparse_point(child, child.lstat()):
                fail("套件 payload 含有連結或特殊檔案。")
            values[child.relative_to(path).as_posix()] = digest_file(child)
    return dict(sorted(values.items()))


def native_install_files(root: Path, staged_target: Path, has_wiki: bool) -> tuple[dict[str, bytes], str]:
    installed: dict[str, bytes] = {}
    state = staged_target / ".agents/skills/codebase-wiki/install-state.json"
    if not state.is_file():
        fail("Codebase LLM Wiki 官方安裝狀態不存在。")
    state_bytes = read_regular(state)
    _verify_native_wiki_state(staged_target, state)
    try:
        state_data = json.loads(state_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        fail("Codebase LLM Wiki 官方安裝狀態格式無效。")
    for relative in state_data["files"]:
        if relative == "wiki" or relative.startswith("wiki/"):
            continue
        source = staged_target / safe_relative(relative)
        if not source.is_file():
            fail(f"Codebase LLM Wiki installer output is missing: {relative}")
        installed[relative] = read_regular(source, FILE_LIMIT)
    installed_state_digest = digest(state_bytes)
    return installed, installed_state_digest


def _mkdir_safe(root: Path, relative: str) -> Path:
    target = assert_safe(root, relative, allow_missing=True)
    target.mkdir(parents=True, exist_ok=True)
    return target


def _action_hash(path: Path) -> str:
    if path.is_dir():
        return digest_tree(path)
    return digest(read_regular(path, EXPANDED_LIMIT))




def _apply_operations(root: Path, stage: Path, operations: list[dict[str, Any]], journal_path: Path, journal: dict[str, Any]) -> None:
    validate_pending_recovery(root, stage, journal)
    journal["operations"] = operations
    journal["phase"] = "applying"
    _atomic_json(journal_path, journal)
    _test_after_apply(0, len(operations))
    for count, operation in enumerate(operations, start=1):
        if operation["kind"] == "agent-block":
            target = assert_safe(root, "AGENTS.md", allow_missing=True)
            current = target.read_text(encoding="utf-8") if target.is_file() else ""
            if managed_block(current) != operation.get("oldBlock"):
                fail("AGENTS.md 在套用期間變更，請先重新執行組合包安裝。")
            result = replace_managed_block(current, operation["newBlock"])
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
            temporary.write_text(result, encoding="utf-8", newline="")
            os.replace(temporary, target)
        else:
            relative = safe_relative(operation["path"])
            target = assert_safe(root, relative, allow_missing=True)
            source = assert_safe(stage, safe_relative(operation["incoming"]), allow_missing=operation.get("delete", False))
            backup = assert_safe(stage, safe_relative(operation["backup"]), allow_missing=True)
            expected_present = operation.get("expectedPreviousPresent")
            if isinstance(expected_present, bool) and target.exists() != expected_present:
                fail(f"Install target changed after preflight; refusing to overwrite it: {relative.as_posix()}")
            expected_previous = operation.get("expectedPreviousSha256")
            if expected_previous is not None and (not target.exists() or _action_hash(target) != expected_previous):
                fail(f"Install target changed after preflight; refusing to overwrite it: {relative.as_posix()}")
            if target.exists():
                backup.parent.mkdir(parents=True, exist_ok=True)
                os.replace(target, backup)
            if not operation.get("delete"):
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(source, target)
        _test_after_apply(count, len(operations))


def _test_after_apply(count: int, total: int) -> None:
    if os.environ.get("GITLAB_WORKSPACE_KIT_TESTING") != "1":
        return
    for variable, action in (("GITLAB_WORKSPACE_KIT_TEST_FAIL_AFTER", "fail"),
                             ("GITLAB_WORKSPACE_KIT_TEST_CRASH_AFTER", "crash")):
        requested = os.environ.get(variable)
        if not requested:
            continue
        target = total if requested == "last" else int(requested)
        if count == target:
            if action == "crash":
                os._exit(86)
            fail(f"Test injection: simulated install failure after operation {count}.")


def external_bmad_present(root: Path) -> bool:
    runtime = root / "_bmad"
    if runtime.exists() or runtime.is_symlink():
        return True
    for relative in (".agents/skills", ".claude/skills"):
        skills = assert_safe(root, relative, allow_missing=True)
        if not skills.exists():
            continue
        if not skills.is_dir():
            fail(f"Cannot inspect existing Skills directory: {relative}")
        if any(bmad_skill_name(child.name) for child in skills.iterdir()):
            return True
    return False


def configured_bmad_config(config: str, project_name: str, profile: str | None) -> bytes:
    start = config.index("[core]") + len("[core]")
    end = config.find("\n[", start)
    end = len(config) if end < 0 else end
    block, count = re.subn(r"(?m)^project_name\s*=.*$",
                           lambda _: "project_name = " + json.dumps(project_name, ensure_ascii=False), config[start:end])
    if count != 1:
        fail("Pinned BMAD config must have one core.project_name setting.")
    updated = config[:start] + block + config[end:]
    if profile is not None:
        topology = "polyrepo" if profile == "group" else "monorepo"
        updated, count = re.subn(r"(?m)^repo_topology\s*=.*$", f'repo_topology = "{topology}"', updated)
        if count != 1 or tomllib.loads(updated).get("modules", {}).get("method", {}).get("repo_topology") != topology:
            fail("BMAD repository topology could not be configured for this installation profile.")
    if tomllib.loads(updated).get("core", {}).get("project_name") != project_name:
        fail("BMAD project name could not be configured for this installation root.")
    return updated.encode("utf-8")


def configure_bmad_payload(payload: dict[str, bytes], project_name: str, profile: str | None = None) -> None:
    config_path = "_bmad/config.toml"
    manifest_path = "_bmad/_config/files-manifest.csv"
    if config_path not in payload:
        fail("Pinned BMAD runtime is missing its project config.")
    try:
        config_bytes = configured_bmad_config(payload[config_path].decode("utf-8"), project_name, profile)
        payload[config_path] = config_bytes
        if manifest_path not in payload:
            return
        reader = csv.DictReader(io.StringIO(payload[manifest_path].decode("utf-8")))
        rows = list(reader)
        matches = [row for row in rows if row.get("path") == "config.toml"]
        if len(matches) != 1 or not reader.fieldnames or "hash" not in reader.fieldnames:
            fail("Pinned BMAD file manifest must identify config.toml exactly once.")
        matches[0]["hash"] = digest(config_bytes)
        output = io.StringIO(newline="")
        writer = csv.DictWriter(output, fieldnames=reader.fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        payload[config_path] = config_bytes
        payload[manifest_path] = output.getvalue().encode("utf-8")
    except (UnicodeDecodeError, csv.Error, ValueError, KeyError) as error:
        if isinstance(error, KitError):
            raise
        fail(f"Pinned BMAD configuration is invalid: {error}")


def bmad_warnings(mode: str) -> list[str]:
    return (["未偵測到 uv；安裝已完成，執行 BMAD 工作流程前請先準備 uv。"]
            if mode == "bundled" and shutil.which("uv") is None else [])


def install(archive: Path, archive_format: str, group_root: Path, expected_version: str, source: str,
           entry_root: str, archive_sha256: str, *, dry_run: bool = False, profile: str = "group") -> dict[str, Any]:
    root = checked_root(group_root)
    if profile not in ("group", "repository"):
        fail("Unknown workflow profile.")
    if profile == "repository":
        probe = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, text=True, encoding="utf-8", timeout=10, check=False)
        if probe.returncode or not Path(probe.stdout.strip()).samefile(root):
            fail("Native repository Skills require an actual Git repository root.")
    if source not in ("gitea", "github", "bundled"):
        fail("組合包來源無效。")
    if archive_format not in ("zip", "tar.xz") or archive_format == "tar.xz" and entry_root != ROOT or archive_format == "zip" and entry_root not in ("", ROOT):
        fail("組合包封裝格式或根目錄無效。")
    if not re.fullmatch(r"[a-f0-9]{64}", archive_sha256) or digest_file(archive) != archive_sha256.lower():
        fail("組合包 SHA-256 與套件索引不符。")
    lock_path = assert_safe(root, INSTALL_LOCK, allow_missing=True)
    preview = tempfile.TemporaryDirectory(prefix="workflow-kit-preview-") if dry_run else None
    stage_parent = Path(preview.name) if preview else _mkdir_safe(root, ".gitlab-workspace/tool-installs")
    with contextlib.ExitStack() as resources:
        if preview:
            resources.enter_context(preview)
        else:
            resources.enter_context(KitInstallLock(lock_path))
            recover_incomplete(root)
        existing_manifest_path = assert_safe(root, MARKER, allow_missing=True)
        old_manifest: dict[str, Any] | None = None
        if existing_manifest_path.exists():
            try:
                old_manifest = json.loads(read_regular(existing_manifest_path).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                fail("現有 GitLab Workspace 組合包紀錄無法讀取；請先保存並檢查。")
            verify_installed(root, old_manifest)
        bmad_mode = ("bundled" if old_manifest and old_manifest.get("bmadMode") == "bundled"
                     else "external" if external_bmad_present(root) else "bundled")
        ensure_no_legacy(root, old_manifest is not None)
        wiki_path = assert_safe(root, "wiki", allow_missing=True)
        if wiki_path.exists() and not wiki_path.is_dir():
            fail("Group 的 wiki 路徑不是資料夾，無法安裝共用知識庫。")
        has_wiki = wiki_path.is_dir()
        stage = stage_path(stage_parent / f"kit-{uuid.uuid4().hex}")
        preparing = stage_path(stage.with_name("." + stage.name + "-preparing"))
        preparing.mkdir()
        try:
            _atomic_json(preparing / "owner.json", {"package": PACKAGE, "group_root": str(root)})
            (preparing / ".gitignore").write_bytes(b"*\n")
            # Publish the owned stage only after its recovery marker exists.
            os.rename(preparing, stage)
        finally:
            if preparing.exists():
                (preparing / "owner.json").unlink(missing_ok=True)
                (preparing / ".gitignore").unlink(missing_ok=True)
                preparing.rmdir()
        journal_path = stage / "transaction.json"
        try:
            entries = extract_zip(archive) if archive_format == "zip" else extract_tar_xz(archive)
            manifest, payload = parse_manifest(entries, expected_version)
            full_profile = manifest["profiles"][profile]
            profile_metadata = full_profile if bmad_mode == "bundled" else full_profile["variants"]["external"]
            if profile == "repository":
                payload = {name[len(f"{ROOT}/repository-payload/"):]: content for name, content in entries.items() if name.startswith(f"{ROOT}/repository-payload/")}
            payload = {name: content for name, content in payload.items() if name in profile_metadata["files"]}
            if set(payload) != set(profile_metadata["files"]):
                fail("Selected profile payload differs from its reviewed file list.")
            if bmad_mode == "bundled":
                configure_bmad_payload(payload, root.name, profile)
            installed_upstream = manifest["upstream"] if bmad_mode == "bundled" else {
                name: value for name, value in manifest["upstream"].items() if name != "bmad-method"}
            manifest = {**manifest, "files": profile_metadata["files"],
                        "payloadSha256": profile_metadata["payloadSha256"],
                        "overlays": profile_metadata["overlays"], "skills": profile_metadata["skills"],
                        "capabilities": profile_metadata["capabilities"], "upstream": installed_upstream}
            gitignore, gitignore_hash, gitignore_original = kit_gitignore(root, manifest["skills"], manifest["files"])
            if (old_manifest and old_manifest.get("profile", "group") == profile and
                    old_manifest.get("version") == expected_version and old_manifest.get("payloadSha256") == manifest["payloadSha256"] and
                    old_manifest.get("bmadMode") == bmad_mode and
                    old_manifest.get("gitignoreBlockSha256") == gitignore_hash and gitignore == gitignore_original and
                    old_manifest.get("source") == source and old_manifest.get("archiveSha256") == archive_sha256):
                shutil.rmtree(stage)
                return {"ok": True, "package": PACKAGE, "version": expected_version, "status": "unchanged",
                        "profile": profile, "source": source, "applied": False, "changed_paths": [], "skills": len(manifest["skills"]),
                        "bmadMode": bmad_mode, "warnings": bmad_warnings(bmad_mode),
                        "upstreamVersions": {name: value["version"] for name, value in manifest["upstream"].items()},
                        "capabilities": profile_metadata["capabilities"]}
            framework_prefix = f"{ROOT}/framework/"
            framework = {name[len(framework_prefix):]: content for name, content in entries.items() if name.startswith(framework_prefix)}
            _copy_extracted_payload(framework, stage / ROOT / "framework")
            _, native_target = prepare_native_wiki(root, stage, entries, has_wiki)
            _, native_state_sha = native_install_files(root, native_target, has_wiki)
            candidate_payload = stage / "candidate" / "payload"
            _copy_extracted_payload(payload, candidate_payload)
            (candidate_payload / ".gitignore").write_bytes(gitignore)
            installed_wiki_skill = candidate_payload / ".agents/skills/codebase-wiki"
            if installed_wiki_skill.exists():
                shutil.rmtree(installed_wiki_skill)
            # Native Wiki upgrades retain obsolete files by default. Retire only
            # the old kit-owned overlay files absent from this reviewed payload.
            for relative, old_hash in (old_manifest or {}).get("files", {}).items():
                if (relative.startswith(".agents/skills/codebase-wiki/")
                        and relative not in payload and not relative.endswith("/install-state.json")):
                    obsolete = assert_safe(native_target, relative, allow_missing=True)
                    if obsolete.exists():
                        if digest(read_regular(obsolete, FILE_LIMIT)) != old_hash:
                            fail(f"Retired Wiki overlay changed in staging: {relative}")
                        obsolete.unlink()
            copy_safe_tree(native_target / ".agents/skills/codebase-wiki", installed_wiki_skill)
            native_state = json.loads(read_regular(native_target / ".agents/skills/codebase-wiki/install-state.json").decode("utf-8"))
            for relative in native_state.get("files", {}):
                if relative.startswith(".agents/skills/codebase-wiki/") or relative == "wiki" or relative.startswith("wiki/"):
                    continue
                source_path = native_target / safe_relative(relative)
                if not source_path.is_file():
                    fail(f"Codebase LLM Wiki installer output is missing: {relative}")
                target_path = candidate_payload / safe_relative(relative)
                target_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source_path, target_path)
            wiki_overlays = {key: {} for key in ("added", "replaced")}
            for overlay_id in ("codebase-wiki", "archify-no-hardlink"):
                overlay = manifest["overlays"].get(overlay_id, {"added": {}, "replaced": {}})
                for key in wiki_overlays:
                    wiki_overlays[key].update(overlay[key])
            native_state_sha = _apply_wiki_overlay(
                candidate_payload, payload, wiki_overlays, profile,
            )
            if not has_wiki:
                copy_safe_tree(native_target / "wiki", candidate_payload / "wiki")
            agent_candidate = candidate_payload / "AGENTS.md"
            if not agent_candidate.exists():
                agent_candidate.parent.mkdir(parents=True, exist_ok=True)
                agent_candidate.write_text("", encoding="utf-8")
            instructions = (candidate_payload / ".agents/gitlab-workspace-kit/group-instructions.md").read_text(encoding="utf-8").strip()
            rendered = replace_managed_block(agent_candidate.read_text(encoding="utf-8"), instructions)
            agent_candidate.write_text(rendered, encoding="utf-8", newline="")
            actual_payload = digest_payload_tree(candidate_payload)
            installed_files = {
                relative: value for relative, value in actual_payload.items()
                if relative.startswith((".agents/skills/", ".agents/gitlab-workspace-kit/", "_bmad/"))
            }
            skill_dirs = sorted(path.name for path in (candidate_payload / ".agents/skills").iterdir() if path.is_dir())
            if skill_dirs != sorted(manifest["skills"]):
                fail("安裝暫存中的 Skills 與組合包 Manifest 不一致。")
            native_block = managed_block(rendered)
            expected_installed = {
                "schema": "gitlab-workspace-kit-installed/v1",
                "profile": profile,
                "bmadMode": bmad_mode,
                "installedRoot": str(root),
                "capabilities": profile_metadata["capabilities"],
                "package": PACKAGE,
                "version": expected_version,
                "workspaceContract": WORKSPACE_CONTRACT,
                "source": source,
                "archiveSha256": archive_sha256.lower(),
                "upstream": manifest["upstream"],
                "overlays": manifest["overlays"],
                "payloadSha256": manifest["payloadSha256"],
                "skills": manifest["skills"],
                "files": installed_files,
                "agentBlockSha256": digest((native_block or "").encode("utf-8")),
                "gitignoreBlockSha256": gitignore_hash,
                "wikiInstallStateSha256": native_state_sha,
            }
            manifest_target = candidate_payload / "tool-manifest.json"
            _atomic_json(manifest_target, expected_installed)
            operations = build_operations(root, stage, candidate_payload, old_manifest, expected_installed,
                                          gitignore_previous_sha256=digest(gitignore_original) if gitignore_original is not None else None)
            changed = [o["path"] for o in operations if not o["hadPrevious"] or
                       o.get("expectedPreviousSha256") != o["newSha256"]]
            if dry_run or not changed:
                shutil.rmtree(stage)
                return {"ok": True, "package": PACKAGE, "version": expected_version,
                        "status": "ready" if changed else "unchanged", "applied": False, "profile": profile,
                        "bmadMode": bmad_mode, "warnings": bmad_warnings(bmad_mode),
                        "upstreamVersions": {name: value["version"] for name, value in manifest["upstream"].items()},
                        "capabilities": profile_metadata["capabilities"],
                        "changed_paths": changed, "skills": len(manifest["skills"])}
            journal = {"schema": "gitlab-workspace-kit-transaction/v1",
                       "group_root": str(root),
                       "id": stage.name, "payloadSha256": manifest["payloadSha256"],
                       "previous_manifest": old_manifest, "installed_manifest": expected_installed,
                       "phase": "prepared", "operations": operations}
            _atomic_json(journal_path, journal)
            _apply_operations(root, stage, operations, journal_path, journal)
            journal["phase"] = "committed"
            _atomic_json(journal_path, journal)
            warnings = bmad_warnings(bmad_mode)
            try:
                for child in stage.iterdir():
                    if child.name not in ("backups", "transaction.json", "owner.json", ".gitignore"):
                        _remove_owned(child)
            except (KitError, OSError):
                warnings.append("WorkflowKit 已提交，安裝暫存清理待重試。")
            return {"ok": True, "package": PACKAGE, "version": expected_version, "source": source, "profile": profile,
                    "bmadMode": bmad_mode, "warnings": warnings,
                    "upstreamVersions": {name: value["version"] for name, value in manifest["upstream"].items()},
                    "capabilities": profile_metadata["capabilities"],
                    "skills": len(manifest["skills"]), "wiki": "preserved" if has_wiki else "seeded",
                    "status": "installed", "applied": True, "changed_paths": changed,
                    "transaction": ".gitlab-workspace/tool-installs/" + stage.name + "/transaction.json"}
        except Exception:
            if journal_path.is_file():
                try:
                    journal = json.loads(journal_path.read_text(encoding="utf-8"))
                    if journal.get("phase") != "committed":
                        _restore_pending(root, stage, journal)
                except Exception as rollback_error:
                    fail(f"套件安裝已停止；回復遇到問題，請保留並檢查 {stage}：{rollback_error}")
            elif stage.exists():
                shutil.rmtree(stage, ignore_errors=True)
            raise


def rollback(group_root: Path, journal_value: Path) -> dict[str, Any]:
    root = checked_root(group_root)
    journal_path = journal_value if journal_value.is_absolute() else root / journal_value
    relative = journal_path.absolute().relative_to(root).as_posix()
    if not re.fullmatch(r"\.gitlab-workspace/tool-installs/kit-[0-9a-f]{32}/transaction\.json", relative):
        fail("Rollback requires an owned retained transaction journal.")
    journal_path = assert_safe(root, relative)
    stage = stage_path(journal_path.parent)
    with KitInstallLock(assert_safe(root, INSTALL_LOCK, allow_missing=True)):
        journal = json.loads(read_regular(journal_path).decode("utf-8"))
        owner = json.loads(read_regular(assert_safe(stage, "owner.json")).decode("utf-8"))
        if (owner != {"package": PACKAGE, "group_root": str(root)}
                or journal.get("schema") != "gitlab-workspace-kit-transaction/v1"
                or journal.get("group_root") != str(root) or journal.get("id") != stage.name
                or journal.get("phase") != "committed"
                or journal.get("payloadSha256") not in {
                    value["payloadSha256"] for profile in PROFILE_MANIFESTS.values()
                    for value in (profile, profile["variants"]["external"])}):
            fail("Rollback transaction identity or reviewed payload differs.")
        current = json.loads(read_regular(assert_safe(root, MARKER)).decode("utf-8"))
        verify_installed(root, current)
        if current != journal.get("installed_manifest"):
            fail("Installed package changed after this transaction.")
        previous = journal.get("previous_manifest")
        if previous is not None:
            trusted_skill_files(previous)
        operations = journal.get("operations")
        if not isinstance(operations, list) or not operations:
            fail("Rollback operations missing.")
        if current.get("bmadMode") != "bundled":
            reject_bmad_operations(operations)
        allowed = transaction_paths(current, previous)
        required = allowed - {"wiki"}
        retired = retired_paths(current, previous)
        seen, backups = set(), set()
        # Validate the entire rollback, including every before-image, before changing anything.
        for operation in operations:
            if not isinstance(operation, dict) or operation.get("kind") != "path":
                fail("Invalid rollback operation.")
            path = operation.get("path")
            if not isinstance(path, str) or safe_relative(path).as_posix() != path or path not in allowed or path in seen:
                fail("Rollback path is duplicate or outside bundle ownership.")
            seen.add(path)
            backup_name = operation.get("backup", "")
            if not re.fullmatch(r"backups/[0-9]{5}", backup_name) or backup_name in backups or operation.get("incoming") != "incoming/" + path:
                fail("Rollback backup identity differs.")
            backups.add(backup_name)
            deleting = operation.get("delete", False)
            if type(deleting) is not bool or deleting and (path not in retired or operation.get("newSha256") is not None):
                fail("Rollback retirement identity differs.")
            target = assert_safe(root, path, allow_missing=deleting)
            if (target.exists() if deleting else _action_hash(target) != operation.get("newSha256")):
                fail("Rollback target changed; preserving it.")
            if type(operation.get("hadPrevious")) is not bool or operation.get("expectedPreviousPresent") != operation["hadPrevious"]:
                fail("Rollback before-image identity differs.")
            backup = assert_safe(stage, backup_name, allow_missing=True)
            if operation["hadPrevious"]:
                if not backup.exists() or _action_hash(backup) != operation.get("expectedPreviousSha256"):
                    fail("Rollback before-image missing or changed.")
                if path.startswith(".agents/skills/") and previous is not None:
                    actual = {path + "/" + p.removeprefix(backup.name + "/"): h
                              for p, h in hash_tree(backup.parent, backup).items()}
                    expected = {p: h for p, h in previous["files"].items() if p.startswith(path + "/")}
                    if actual != expected:
                        fail("Rollback Skill before-image differs from trusted installed files.")
                if path.startswith("_bmad/") and previous is not None:
                    if digest(read_regular(backup, FILE_LIMIT)) != bmad_files(previous).get(path):
                        fail("Rollback BMAD runtime before-image differs from trusted installed files.")
                if path == MARKER and json.loads(read_regular(backup).decode("utf-8")) != previous:
                    fail("Rollback previous manifest differs.")
            elif backup.exists():
                fail("Unexpected rollback before-image.")
        if not required.issubset(seen):
            fail("Rollback operations omit a bundle-managed path.")
        _recover_transaction(root, stage, journal)
        return {"ok": True, "package": PACKAGE, "status": "rolled-back", "transaction": relative}


def build_operations(root: Path, stage: Path, payload: Path, old_manifest: dict[str, Any] | None,
                     installed: dict[str, Any], *, gitignore_previous_sha256: str | None) -> list[dict[str, Any]]:
    operations: list[dict[str, Any]] = []
    old_skill_names = set(old_manifest.get("skills", [])) if old_manifest else set()
    skill_root = payload / ".agents/skills"
    new_skills = sorted(skill_root.iterdir(), key=lambda item: item.name)
    for skill in new_skills:
        if not skill.is_dir() or skill.is_symlink():
            fail("Bundle Skill path is not a regular directory.")
        relative = skill.relative_to(payload).as_posix()
        destination = assert_safe(root, relative, allow_missing=True)
        if (destination.exists() and bmad_skill_name(skill.name)
                and (not old_manifest or old_manifest.get("bmadMode") != "bundled")):
            fail(f"An unowned BMAD Skill path appeared after preflight; preserving it: {relative}")
        if destination.exists() and skill.name not in old_skill_names:
            fail(f"A Skill path is already owned by another tool; refusing to overwrite it: {relative}")

    current_agent = assert_safe(root, "AGENTS.md", allow_missing=True)
    current = read_regular(current_agent, FILE_LIMIT).decode("utf-8") if current_agent.exists() else ""
    old_body = managed_block(current)
    if old_manifest:
        if old_body is None or digest(old_body.encode("utf-8")) != old_manifest.get("agentBlockSha256"):
            fail("The GitLab Workspace block in AGENTS.md was changed locally.")
    elif old_body is not None:
        fail("AGENTS.md already has a GitLab Workspace block without an install record.")
    agent_source = payload / "AGENTS.md"
    new_body = managed_block(read_regular(agent_source, FILE_LIMIT).decode("utf-8"))
    if new_body is None or digest(new_body.encode("utf-8")) != installed.get("agentBlockSha256"):
        fail("The staged GitLab Workspace block does not match the install record.")

    relative_paths = [(skill.relative_to(payload).as_posix(), skill.relative_to(payload).as_posix()) for skill in new_skills]
    relative_paths += [(relative, relative) for relative in (".agents/gitlab-workspace-kit", "Codex.md", ".codex/config.toml", ".codex/hooks.json", "AGENTS.md", ".gitignore")]
    relative_paths += [(relative, relative) for relative in sorted(installed.get("files", {}))
                       if relative.startswith("_bmad/")]
    if (payload / "wiki").exists():
        relative_paths.append(("wiki", "wiki"))
    relative_paths += [(None, name) for name in sorted(retired_paths(installed, old_manifest))]
    relative_paths.append(("tool-manifest.json", MARKER))
    for ordinal, (source_relative, relative) in enumerate(relative_paths):
        deleting = source_relative is None
        source_path = payload / source_relative if source_relative else None
        if source_path is not None and not source_path.exists():
            continue
        destination = assert_safe(root, relative, allow_missing=True)
        if relative == ".gitignore" and (
                destination.exists() != (gitignore_previous_sha256 is not None) or
                destination.exists() and _action_hash(destination) != gitignore_previous_sha256):
            fail(".gitignore changed during preflight; preserving it. Please retry installation.")
        bundle_owned = (relative.startswith(".agents/skills/") or relative == ".agents/gitlab-workspace-kit"
                        or relative.startswith("_bmad/"))
        if destination.exists() and bundle_owned and not old_manifest:
            fail(f"A bundle-managed path already exists; refusing to overwrite it: {relative}")
        if destination.exists() and relative.startswith("_bmad/") and relative not in old_manifest.get("files", {}):
            fail(f"An unowned BMAD runtime path appeared after preflight; preserving it: {relative}")
        if relative == "wiki" and destination.exists():
            fail("Group/wiki appeared after preflight; preserving it and stopping the install.")
        incoming = f"incoming/{relative}"
        staged_input = stage / incoming
        staged_input.parent.mkdir(parents=True, exist_ok=True)
        if source_path is not None:
            os.replace(source_path, staged_input)
        previous_present = (gitignore_previous_sha256 is not None) if relative == ".gitignore" else destination.exists()
        operation: dict[str, Any] = {
            "kind": "path", "path": relative, "backup": f"backups/{ordinal:05d}",
            "incoming": incoming, "hadPrevious": previous_present,
            "expectedPreviousPresent": previous_present,
            "newSha256": None if deleting else _action_hash(staged_input),
        }
        if deleting:
            if not previous_present:
                fail(f"Retired managed path disappeared after verification: {relative}")
            previous_digest = retired_path_digest(old_manifest, relative)
            if _action_hash(destination) != previous_digest:
                fail(f"Retired managed path contains modified or unowned files; preserving it: {relative}")
            operation["delete"] = True
            operation["expectedPreviousSha256"] = previous_digest
        elif previous_present:
            operation["expectedPreviousSha256"] = gitignore_previous_sha256 if relative == ".gitignore" else _action_hash(destination)
        operations.append(operation)
    return operations

def _verified_installed_marker(root: Path) -> tuple[dict[str, Any], str] | None:
    marker = assert_safe(root, MARKER, allow_missing=True)
    if not marker.exists():
        return None
    try:
        content = read_regular(marker)
        raw = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        fail("已安裝組合包紀錄無法讀取。")
    verify_installed(root, raw)
    return raw, digest(content)


def _preflight_existing_workflow(root: Path) -> dict[str, Any] | None:
    verified = _verified_installed_marker(root)
    return verified[0] if verified else None


def installed_capabilities(raw: dict[str, Any]) -> list[str]:
    profile = raw.get("profile", "group")
    reviewed = trusted_package(raw)
    if reviewed and "capabilities" in reviewed:
        return list(reviewed["capabilities"])
    if raw.get("version") == VERSION and raw.get("payloadSha256") == PROFILE_MANIFESTS[profile]["payloadSha256"]:
        return PROFILE_MANIFESTS[profile]["capabilities"]
    capabilities = [c for c in PROFILE_MANIFESTS[profile]["capabilities"] if c != "functional-exploration"]
    if "release-reviewer" not in raw.get("skills", []):
        capabilities.remove("release-review")
    if "security-reviewer" not in raw.get("skills", []):
        capabilities = [c for c in capabilities if c != "security-review"]
    if "bmad-method" not in raw.get("upstream", {}):
        capabilities = [capability for capability in capabilities if capability != "bmad-workflow"]
    return capabilities




def inspect_status(root_value: Path, expected_version: str) -> dict[str, Any]:
    root = checked_root(root_value)
    try:
        # Status is strictly read-only: a crashed or concurrent transaction is
        # resolved only by an explicit installer operation under its lock.
        stage_parent = assert_safe(root, ".gitlab-workspace/tool-installs", allow_missing=True)
        if stage_parent.exists():
            if not stage_parent.is_dir():
                fail("套件安裝暫存路徑不是資料夾。")
            for stage in sorted(stage_parent.iterdir(), key=lambda item: item.name):
                if not stage.name.startswith("kit-"):
                    continue
                stage = stage_path(stage)
                if stage.is_symlink() or _is_reparse_point(stage, stage.lstat()) or not stage.is_dir() or not re.fullmatch(r"kit-[0-9a-f]{32}", stage.name):
                    fail("找到不安全的套件安裝暫存路徑；請人工檢查。")
                owner = json.loads(read_regular(assert_safe(stage, "owner.json")).decode("utf-8"))
                if owner != {"package": PACKAGE, "group_root": str(root)}:
                    fail("Transaction owner differs; preserving it.")
                journal_path = assert_safe(stage, "transaction.json", allow_missing=True)
                if not journal_path.exists():
                    fail("發現未完成的套件交易；請執行安裝或修復以處理。")
                journal = json.loads(read_regular(journal_path).decode("utf-8"))
                if journal.get("phase") != "committed":
                    installed = journal.get("installed_manifest", {})
                    if installed.get("bmadMode") != "bundled":
                        reject_bmad_operations(journal.get("operations", []))
                if (journal.get("schema") != "gitlab-workspace-kit-transaction/v1" or journal.get("group_root") != str(root)
                        or journal.get("id") != stage.name or journal.get("phase") != "committed"):
                    fail("發現未完成或無法確認的套件交易；請執行安裝或修復以處理。")
        verified = _verified_installed_marker(root)
        if verified:
            raw, marker_sha = verified
            profile = raw.get("profile", "group")
            metadata = {"version": raw["version"], "source": raw["source"], "profile": profile,
                        "workspaceContract": raw.get("workspaceContract"), "installerApi": 1,
                        "statusContract": 1, "integrity": "verified", "installedManifestSha256": marker_sha,
                        "upstreamVersions": {name: item["version"] for name, item in raw["upstream"].items()},
                        "capabilities": installed_capabilities(raw)}
            if raw.get("bmadMode") in ("bundled", "external"):
                metadata["bmadMode"] = raw["bmadMode"]
            profile_manifest = PROFILE_MANIFESTS[profile]
            expected_profile = (profile_manifest["variants"]["external"]
                                if raw.get("bmadMode") == "external" else profile_manifest)
            status = "installed" if (raw["version"] == expected_version and
                raw.get("payloadSha256") == expected_profile["payloadSha256"] and
                raw.get("local_update") is None) else "update-available"
            return {"ok": True, "status": status, **metadata}
        old = legacy_paths(root, include_installed=True)
        if old:
            return {"ok": True, "status": "needs-cleanup", "message": "請依組合包 cleanup 文件人工移除舊工具，保留 Wiki 與工作紀錄。", "legacyPaths": old[:24], "statusContract": 1, "integrity": "unknown"}
        return {"ok": True, "status": "missing", "statusContract": 1, "integrity": "missing"}
    except UnknownPackageIdentity as error:
        return {"ok": True, "status": "error", "statusContract": 1, "integrity": "unverified",
                "errorCode": "unknown-package-identity", "message": str(error)}
    except (KitError, OSError, ValueError, TypeError, KeyError) as error:
        return {"ok": True, "status": "error", "statusContract": 1, "integrity": "unverified", "message": str(error) or "組合包安裝記錄無法驗證。"}


def run() -> int:
    parser = argparse.ArgumentParser(description="Verify and atomically install the GitLab Workspace workflow kit.")
    subcommands = parser.add_subparsers(dest="action", required=True)
    inspect_parser = subcommands.add_parser("inspect")
    inspect_parser.add_argument("archive", type=Path)
    inspect_parser.add_argument("--format", choices=("zip", "tar.xz"), required=True)
    inspect_parser.add_argument("--expected-version", required=True)
    status_parser = subcommands.add_parser("status")
    status_parser.add_argument("group_root", type=Path)
    status_parser.add_argument("--expected-version", required=True)
    install_parser = subcommands.add_parser("install")
    install_parser.add_argument("archive", type=Path)
    install_parser.add_argument("group_root", type=Path)
    install_parser.add_argument("version")
    install_parser.add_argument("source", choices=("gitea", "github", "bundled"))
    install_parser.add_argument("--format", choices=("zip", "tar.xz"), required=True)
    install_parser.add_argument("--entry-root", default="")
    install_parser.add_argument("--archive-sha256", required=True)
    install_parser.add_argument("--profile", choices=("group", "repository"), default="group")
    install_parser.add_argument("--dry-run", action="store_true", help="Validate and preview in system temp without changing the Group.")
    rollback_parser = subcommands.add_parser("rollback")
    rollback_parser.add_argument("group_root", type=Path)
    rollback_parser.add_argument("journal", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "inspect":
            manifest, payload = import_package(args.archive, args.format, args.expected_version)
            print(json.dumps({"ok": True, "package": PACKAGE, "version": manifest["version"],
                              "profiles": {name: {"capabilities": value["capabilities"], "skills": value["skills"]} for name, value in manifest["profiles"].items()},
                              "upstreamVersions": {name: value["version"] for name, value in manifest["upstream"].items()},
                              "workspaceContract": manifest["workspaceContract"], "sha256": digest_file(args.archive),
                              "skills": len(manifest["skills"]), "files": len(payload)}, ensure_ascii=False))
            return 0
        if args.action == "status":
            print(json.dumps(inspect_status(args.group_root, args.expected_version), ensure_ascii=False))
            return 0
        if args.action == "rollback":
            print(json.dumps(rollback(args.group_root, args.journal), ensure_ascii=False))
            return 0
        result = install(args.archive, args.format, args.group_root, args.version, args.source,
                         args.entry_root, args.archive_sha256, dry_run=args.dry_run, profile=args.profile)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (KitError, KeyError, OSError, ValueError, EOFError, subprocess.SubprocessError, tarfile.TarError,
            lzma.LZMAError, zipfile.BadZipFile, RuntimeError) as error:
        print(json.dumps({"ok": False, "error": str(error) or "組合包安裝已安全停止。"}, ensure_ascii=False), file=sys.stderr)
        return 1


def standalone() -> int:
    parser = argparse.ArgumentParser(description="Install WorkflowKit into a Repo or Group")
    parser.add_argument('--target', required=True, type=Path)
    parser.add_argument('--profile', choices=('auto', 'group', 'repository'), default='auto')
    parser.add_argument('--source', choices=('github', 'gitea'), default='github')
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        root = checked_root(args.target)
        profile = args.profile
        if profile == 'auto':
            result = subprocess.run(['git', '-C', str(root), 'rev-parse', '--show-toplevel'],
                                    capture_output=True, text=True, encoding='utf-8', timeout=30)
            profile = 'repository' if result.returncode == 0 and Path(result.stdout.strip()).resolve() == root else 'group'
        with tempfile.TemporaryDirectory(prefix='workflowkit-package-') as temporary:
            archive = args.archive
            if archive is None:
                source = Path(__file__).resolve().parent
                if not (source / 'manifest.json').is_file():
                    fail('請在解壓後的 workflow-kit 目錄執行，或使用 --archive 指定 Release ZIP。')
                archive = Path(temporary) / 'workflowkit.zip'
                with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as stream:
                    for path in sorted(source.rglob('*')):
                        if path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
                            fail('解壓後的整合包不可包含連結。')
                        if path.is_file() and '__pycache__' not in path.parts and path.suffix not in ('.pyc', '.pyo'):
                            relative = safe_relative(path.relative_to(source).as_posix())
                            stream.write(path, f'{ROOT}/{relative}')
            result = install(archive, 'zip', root, VERSION, args.source, ROOT, digest_file(archive),
                             dry_run=args.dry_run, profile=profile)
            print(json.dumps(result, ensure_ascii=False))
            return 0
    except (KitError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(standalone() if '--target' in sys.argv[1:] else run())
