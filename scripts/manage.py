#!/usr/bin/env python3
'''四视频技能统一安装器：plan / install / check / restore（仅标准库，本机执行、不联网）。

仓库根 = 本脚本所在目录的父目录。仓库内四个技能目录：
  creator-top10-download  video-style-analysis  video-topic-planning  video-pipeline

默认注册 <home>/.codex/skills、<home>/.workbuddy/skills、<home>/.dsh/skills，
每个目录下建 4 条指向仓库同名目录的绝对符号链接；--extra 可再注册一个同目标镜像；
--legacy-root 显式开启旧路径兼容（默认不碰）：skills/ 前三个技能、视频制作全流程、
四个视频Skill使用指南.md -> 仓库根同名文件。

退出码：0 成功或无事可做；1 check 失败或 restore 有跳过；2 拒绝；3 install 失败已回滚。
'''

import argparse
import json
import os
import random
import re
from pathlib import Path
import shutil
import sys
import time

SKILLS = ('creator-top10-download', 'video-style-analysis', 'video-topic-planning', 'video-pipeline')
WORKBENCH = ('.codex/skills', '.workbuddy/skills', '.dsh/skills')
LEGACY_SKILL_DIRS = (
    ('skills/creator-top10-download', 'creator-top10-download'),
    ('skills/video-style-analysis', 'video-style-analysis'),
    ('skills/video-topic-planning', 'video-topic-planning'),
    ('视频制作全流程', 'video-pipeline'),
)
LEGACY_GUIDE = '四个视频Skill使用指南.md'
LEGACY_PIPELINE_MARKERS = ('PIPELINE.md', '工具', '组件库', 'styles')
DEPENDENCIES = {
    'creator-top10-download': (
        ('配套文件', 'scripts/check_env.py'),
        ('配套文件', 'scripts/record_lesson.py'),
        ('配套文件', 'references/lessons-learned.md'),
        ('技能声明', 'SKILL.md'),
        ('热榜脚本', 'scripts/bili_top10.py'),
        ('下载脚本', 'scripts/download_list.py'),
        ('抖音说明', 'references/douyin.md'),
    ),
    'video-style-analysis': (
        ('配套文件', '视频风格拆解与入库全流程.md'),
        ('配套文件', 'templates/规范简版.md'),
        ('配套文件', 'templates/theme.json'),
        ('配套文件', 'templates/评分表模板.md'),
        ('配套文件', 'templates/逐秒表模板.md'),
        ('技能声明', 'SKILL.md'),
        ('拆解工具', 'tools/vsa.py'),
        ('规范模板', 'templates/规范完整.md'),
        ('组件动效清单', 'templates/组件动效清单.md'),
        ('候选骨架', 'templates/候选骨架.json'),
    ),
    'video-topic-planning': (
        ('技能声明', 'SKILL.md'),
        ('内容单模板', 'assets/标准内容单模板.md'),
    ),
    'video-pipeline': (
        ('配套文件', 'verify.sh'),
        ('配套文件', '分段制作规范.md'),
        ('配套文件', '视觉规范模板.md'),
        ('配套文件', '配音与预检.md'),
        ('配套文件', '工具/增量渲染.py'),
        ('配套文件', '工具/素材索引.py'),
        ('配套文件', '工具/风格执行.py'),
        ('配套文件', '工具/风格场景.py'),
        ('配套文件', '工具/风格验收.py'),
        ('配套文件', '组件库/comp_lib/theme.py'),
        ('配套文件', '组件库/comp_lib/fonts.py'),
        ('配套文件', 'styles/README.md'),
        ('配套文件', '工具/教学示例.json'),
        ('技能声明', 'SKILL.md'),
        ('流程文件', 'PIPELINE.md'),
        ('时间轴工具', ('tools/时间轴.py', '工具/时间轴.py')),
        ('环境预检', ('tools/环境预检.py', '工具/环境预检.py')),
        ('视觉验收', ('tools/视觉验收.py', '工具/视觉验收.py')),
        ('配音工具', ('tools/新片配音.py', '工具/新片配音.py')),
        ('风格目录', ('styles', '风格')),
        ('组件库代码', ('组件库/comp_lib', 'components/comp_lib')),
        ('组件注册表', ('组件库/registry/components.json', 'components/registry/components.json')),
    ),
}
EXIT_OK = 0
EXIT_FAIL = 1
EXIT_REFUSE = 2
EXIT_ROLLBACK = 3


def repo_root():
    return os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def within(path, base):
    try:
        return os.path.commonpath([os.path.realpath(path), os.path.realpath(base)]) == os.path.realpath(base)
    except ValueError:
        return False


def within_unresolved(path, base):
    '''链接位置判断：父目录解析后拼接基名，不跟随最后一级（按原样判断，避免把合法链接当成落进仓库）。'''
    try:
        return os.path.commonpath([os.path.abspath(path), os.path.realpath(base)]) == os.path.realpath(base)
    except ValueError:
        return False


def skills_dirs(home, extras):
    return [os.path.join(home, w) for w in WORKBENCH] + list(extras)


def read_skill_name(path):
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as fh:
            head = fh.read(4096)
    except OSError:
        return None
    parts = head.split('---', 2)
    if len(parts) < 3:
        return None
    for line in parts[1].splitlines():
        text = line.strip()
        if text.startswith('name:'):
            value = text.split(':', 1)[1].strip()
            return value.strip('\u0022\u0027')
    return None


def build_specs(root, home, extras, legacy):
    specs = []
    for d in skills_dirs(home, extras):
        for skill in SKILLS:
            specs.append({
                'site': os.path.join(d, skill),
                'target': os.path.join(root, skill),
                'kind': 'dir',
                'skill': skill,
                'strict': True,
                'markers': ('SKILL.md',),
            })
    if legacy:
        for rel, skill in LEGACY_SKILL_DIRS:
            markers = LEGACY_PIPELINE_MARKERS if skill == 'video-pipeline' else ('SKILL.md',)
            specs.append({
                'site': os.path.join(legacy, rel),
                'target': os.path.join(root, skill),
                'kind': 'dir',
                'skill': skill,
                'strict': False,
                'markers': markers,
            })
        specs.append({
            'site': os.path.join(legacy, LEGACY_GUIDE), 'target': os.path.join(root, LEGACY_GUIDE),
            'kind': 'file', 'skill': None, 'strict': False, 'markers': (),
        })
    return specs


BUILTINS = ('a-black-boldcut', 'b-cream-cards', 'grid-black-ai', 'yeli-ink-paper',
            'yeli-ink-dark', 'evidence-card-flow', 'evidence-card-flow-spec')
# 同时检查正文与行内代码里的文件名。
FILE_REF = re.compile(r'(?:[~\w.-]+/|/)*[\w.-]+\.(?:md|py|svg|png|jpe?g|webp|mp4|wav|csv|json|html)\b', re.I)


def style_issues(base):
    styles = Path(base) / 'styles'
    if not styles.is_dir():
        styles = Path(base) / '风格'
    for slug in BUILTINS:
        doc = styles / (slug + '.md')
        if not within(doc, base) or not doc.is_file():
            yield '缺依赖或越界：' + str(doc)
            continue
        for n, line in enumerate(doc.read_text(encoding='utf-8').splitlines(), 1):
            refs = re.findall(r'\]\(([^)]+)\)', line)
            refs += FILE_REF.findall(re.sub(r'\]\([^)]+\)', ']', line))
            for ref in set(refs):
                ref = ref.split('#')[0]
                if not ref:
                    continue
                target = styles / ref
                if os.path.isabs(ref) or not within(target, base) or not target.is_file():
                    yield f'{doc.name}:{n} 风格引用缺失或越界：{ref}'


def repo_issues(root):
    issues = []
    for skill in SKILLS:
        base = os.path.join(root, skill)
        if not os.path.isdir(base) or os.path.islink(base):
            issues.append('仓库缺技能目录或目录为外链：' + base)
            continue
        for path in Path(base).rglob('*'):
            if path.is_symlink() and (not within(path, base) or not path.exists()):
                issues.append('技能链接越界或失效：' + str(path))
        name = read_skill_name(os.path.join(base, 'SKILL.md'))
        if name != skill:
            issues.append(base + ' 的 SKILL.md name=' + str(name) + '，与目录名不一致')
            continue
        for label, rel in DEPENDENCIES[skill]:
            alts = (rel,) if isinstance(rel, str) else rel
            if not any(os.path.exists(os.path.join(base, a)) for a in alts):
                issues.append(skill + ' 缺依赖：' + label + '（' + ' 或 '.join(alts) + '）')
    issues.extend(style_issues(os.path.join(root, "video-pipeline")))
    return issues


def topology_issues(root, specs, dirs, backup=None):
    issues = []
    if not os.path.isdir(root):
        return ['仓库根不存在：' + root]
    for d in dirs:
        if within(d, root) or within(root, d):
            issues.append('技能目录与仓库互相包含（会成环）：' + d)
    for spec in specs:
        parent = os.path.dirname(spec['site'])
        probe = os.path.join(os.path.realpath(parent), os.path.basename(spec['site']))
        if within_unresolved(probe, root):
            issues.append('链接位置位于仓库内：' + spec['site'])
    if backup is not None:
        if os.path.lexists(backup):
            issues.append('备份目录必须新建，已存在：' + backup)
        elif within(backup, root):
            issues.append('备份目录不能位于仓库内：' + backup)
        else:
            for d in dirs:
                if within(backup, d):
                    issues.append('备份目录不能位于技能目录内：' + backup)
            for spec in specs:
                if within(backup, spec['site']):
                    issues.append('备份目录不能位于将被替换的条目内：' + backup)
    return issues


def classify(spec):
    site = spec['site']
    target = spec['target']
    if not os.path.lexists(site):
        return 'create', '尚未安装'
    if os.path.islink(site):
        if os.path.realpath(site) == os.path.realpath(target):
            return 'ok', '已是预期链接'
        return 'replace', '现有链接指向别处或已断链'
    if os.path.isdir(site):
        if spec['strict']:
            name = read_skill_name(os.path.join(site, 'SKILL.md'))
            if name != spec['skill']:
                return 'refuse', '现有真实目录不是预期技能（SKILL.md name=' + str(name) + '）'
            return 'replace', '现有真实目录（备份后替换为链接）'
        if not os.listdir(site):
            return 'replace', '现有空目录（备份后替换为链接）'
        if any(os.path.exists(os.path.join(site, m)) for m in spec['markers']):
            return 'replace', '现有目录含预期标记（备份后替换为链接）'
        return 'refuse', '现有目录不含任何预期标记，来源不明'
    if spec['strict']:
        return 'refuse', '链接位置是真实文件而不是技能目录'
    return 'replace', '现有同名文件（备份后替换为链接）'


def atomic_write_json(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def show_head(root, home, extras, legacy):
    print('仓库根：' + root)
    for d in skills_dirs(home, extras):
        print('技能目录：' + d)
    if legacy:
        print('旧路径根：' + legacy)


def print_issues(tag, issues):
    for issue in issues:
        print('[' + tag + '] ' + issue)


def do_plan(root, home, extras, legacy, specs):
    show_head(root, home, extras, legacy)
    issues = topology_issues(root, specs, skills_dirs(home, extras))
    issues += repo_issues(root)
    print_issues('REFUSE', issues)
    counts = {'ok': 0, 'create': 0, 'replace': 0, 'refuse': 0}
    tags = {'ok': '[OK]     ', 'create': '[NEW]    ', 'replace': '[BACKUP] ', 'refuse': '[REFUSE] '}
    for spec in specs:
        act, note = classify(spec)
        counts[act] += 1
        print(tags[act] + spec['site'] + ' -> ' + spec['target'] + '（' + note + '）')
    print('——')
    print('已是预期 ' + str(counts['ok']) + '，待新建 ' + str(counts['create'])
          + '，待备份替换 ' + str(counts['replace']) + '，拒绝 ' + str(counts['refuse']))
    if issues or counts['refuse']:
        print('结论：存在不安全项，install 会被拒绝，本次未写入任何文件。')
        return EXIT_REFUSE
    return EXIT_OK


def move_away(src, dst):
    '''把位置挪到别处：链接按原样重建为链接，目录/文件整体移动。'''
    if os.path.islink(src):
        os.symlink(os.readlink(src), dst)
        os.unlink(src)
        return
    shutil.move(src, dst)


def rollback(journal, backup, manifest):
    for kind, a, b in reversed(journal):
        try:
            if kind == 'link':
                if os.path.islink(a) and os.readlink(a) == b:
                    os.unlink(a)
            elif kind in ('move', 'added'):
                if os.path.lexists(b) and not os.path.lexists(a):
                    move_away(b, a)
            elif kind == 'unlink':
                if not os.path.lexists(a):
                    os.symlink(b, a)
        except OSError:
            pass
    manifest['state'] = 'rolled_back'
    manifest['rolled_back_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
    try:
        atomic_write_json(os.path.join(backup, 'manifest.json'), manifest)
    except OSError:
        pass


def do_install(root, home, extras, legacy, specs, backup_arg):
    show_head(root, home, extras, legacy)
    dirs = skills_dirs(home, extras)
    issues = topology_issues(root, specs, dirs)
    if issues:
        print_issues('REFUSE', issues)
        print('结论：配置不安全，未做任何写入。')
        return EXIT_REFUSE
    issues = repo_issues(root)
    if issues:
        print_issues('REFUSE', issues)
        print('结论：仓库技能或依赖不完整，未做任何写入。')
        return EXIT_REFUSE
    todo = []
    refused = []
    for spec in specs:
        act, note = classify(spec)
        if act == 'refuse':
            refused.append((spec, note))
        elif act != 'ok':
            todo.append((spec, act))
    if refused:
        for spec, note in refused:
            print('[REFUSE] ' + spec['site'] + '：' + note)
        print('结论：存在不能安全替换的条目，未做任何写入。')
        return EXIT_REFUSE
    if not todo:
        print('已是预期状态，无需变更（幂等）。共 ' + str(len(specs)) + ' 条链接检查通过。')
        return EXIT_OK
    if not backup_arg:
        print('[REFUSE] 需要 --backup 指定一个尚不存在的新备份目录（将有 ' + str(len(todo)) + ' 项变更）。')
        return EXIT_REFUSE
    backup = os.path.abspath(os.path.expanduser(backup_arg))
    issues = topology_issues(root, specs, dirs, backup)
    if issues:
        print_issues('REFUSE', issues)
        return EXIT_REFUSE
    try:
        os.makedirs(backup, exist_ok=False)
    except OSError as exc:
        print('[REFUSE] 无法新建备份目录：' + str(exc))
        return EXIT_REFUSE
    manifest = {
        'version': 3,
        'created_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'repo_root': root,
        'config': {'home': home, 'extra': list(extras), 'legacy_root': legacy},
        'state': 'installing',
        'entries': [],
        'links': [{'site': s['site'], 'target': s['target'], 'created': False} for s in specs],
    }
    link_recs = dict((rec['site'], rec) for rec in manifest['links'])
    atomic_write_json(os.path.join(backup, 'manifest.json'), manifest)
    journal = []
    counts = {'create': 0, 'replace': 0}
    try:
        for spec, act in todo:
            site = spec['site']
            target = spec['target']
            parent = os.path.dirname(site)
            if not os.path.isdir(parent):
                os.makedirs(parent)
            if act == 'replace':
                seq = len(manifest['entries']) + 1
                stored = '%02d_%s' % (seq, os.path.basename(site))
                manifest['entries'].append({
                    'seq': seq,
                    'origin': site,
                    'stored': stored,
                    'expected_link': target,
                    'kind': 'symlink' if os.path.islink(site) else ('dir' if os.path.isdir(site) else 'file'),
                    'link_target': os.readlink(site) if os.path.islink(site) else None,
                })
                atomic_write_json(os.path.join(backup, 'manifest.json'), manifest)
                move_away(site, os.path.join(backup, stored))
                journal.append(('move', site, os.path.join(backup, stored)))
            if os.path.lexists(site):
                raise RuntimeError('链接位置仍存在：' + site)
            os.symlink(target, site)
            journal.append(('link', site, target))
            link_recs[site]['created'] = True
            atomic_write_json(os.path.join(backup, 'manifest.json'), manifest)
            counts[act] += 1
        manifest['state'] = 'installed'
        manifest['installed_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        atomic_write_json(os.path.join(backup, 'manifest.json'), manifest)
    except Exception as exc:
        rollback(journal, backup, manifest)
        print('[FAIL] install 失败，已回滚：' + str(exc))
        print('备份目录保留（含 manifest 与回滚记录）：' + backup)
        return EXIT_ROLLBACK
    print('已安装：新建 ' + str(counts['create']) + ' 条，备份替换 ' + str(counts['replace']) + ' 条')
    print('备份目录：' + backup)
    return EXIT_OK


def link_ok(spec):
    return os.path.islink(spec['site']) and os.path.realpath(spec['site']) == os.path.realpath(spec['target'])


def probe_name(idx):
    return '.sync-probe-%d-%d-%d' % (int(time.time() * 1000), idx, random.randint(1000, 9999))


def run_write_tests(specs):
    '''每个工作台入口轮流写一条内容，其它入口读到同一内容；只清理本次成功创建的文件，链接不合格的入口不写。'''
    failures = []
    groups = {}
    for spec in specs:
        if spec['skill'] and spec['kind'] == 'dir' and link_ok(spec):
            groups.setdefault((spec['skill'], os.path.realpath(spec['target'])), []).append(spec['site'])
    for (skill, target), sites in sorted(groups.items()):
        sites = sorted(sites)
        if len(sites) < 2:
            continue
        ok_rounds = 0
        for idx, writer in enumerate(sites):
            name = probe_name(idx)
            probe = os.path.join(writer, name)
            created = False
            try:
                with open(probe, 'w', encoding='utf-8') as fh:
                    fh.write('round%d %s' % (idx, skill))
                created = True
            except OSError as exc:
                failures.append('[FAIL] ' + skill + ' 写入失败（' + writer + '）：' + str(exc))
                continue
            try:
                with open(probe, 'r', encoding='utf-8') as fh:
                    expected = fh.read()
                for other in sites:
                    if other == writer:
                        continue
                    try:
                        with open(os.path.join(other, name), 'r', encoding='utf-8') as fh:
                            got = fh.read()
                    except OSError as exc:
                        failures.append('[FAIL] ' + skill + ' 读取失败（' + other + '）：' + str(exc))
                        continue
                    if got != expected:
                        failures.append('[FAIL] ' + skill + ' 内容不可见或不一致（' + other + '）')
                ok_rounds += 1
            finally:
                if created and os.path.lexists(probe):
                    try:
                        os.unlink(probe)
                    except OSError as exc:
                        failures.append('[FAIL] 探针未能清理：' + probe + '（' + str(exc) + '）')
        print('[TEST] ' + skill + '：' + str(ok_rounds) + '/' + str(len(sites)) + ' 个入口轮流写入，互见通过')
    return failures


def do_check(root, home, extras, legacy, specs, write_test=False):
    show_head(root, home, extras, legacy)
    failures = repo_issues(root)
    for spec in specs:
        site = spec['site']
        if not os.path.lexists(site):
            failures.append('[FAIL] 缺少链接：' + site)
            continue
        if not os.path.islink(site):
            failures.append('[FAIL] 不是符号链接：' + site)
            continue
        if not link_ok(spec):
            failures.append('[FAIL] 链接指向不一致：' + site + ' -> ' + os.readlink(site))
            continue
        if spec['strict']:
            want = os.path.join(spec['target'], 'SKILL.md')
            got = os.path.join(site, 'SKILL.md')
            try:
                if not os.path.samefile(want, got):
                    failures.append('[FAIL] SKILL.md 不是同一实体：' + got)
            except OSError:
                failures.append('[FAIL] SKILL.md 不可达：' + got)
        elif spec['markers'] and not any(os.path.exists(os.path.join(site, m)) for m in spec['markers']):
            failures.append('[FAIL] 目录内看不到预期标记：' + site)
    if write_test:
        failures.extend(run_write_tests(specs))
    for f in failures:
        print(f)
    if failures:
        print('结论：' + str(len(failures)) + ' 项失败，共检查 ' + str(len(specs)) + ' 条链接。')
        return EXIT_FAIL
    print('结论：全部通过，共 ' + str(len(specs)) + ' 条链接；技能声明与必备依赖齐全。')
    return EXIT_OK


def restore_manifest_issues(root, backup, manifest, allowed):
    issues = []
    if not isinstance(manifest, dict):
        return ['manifest 不是 JSON 对象']
    repo = manifest.get('repo_root')
    if not isinstance(repo, str) or os.path.realpath(repo) != os.path.realpath(root):
        issues.append('manifest 的 repo_root 与当前仓库不一致：' + str(repo))
    links = manifest.get('links')
    if not isinstance(links, list):
        issues.append('manifest 缺 links 列表')
        links = []
    seen_sites = set()
    for idx, rec in enumerate(links):
        if not isinstance(rec, dict):
            issues.append('links[%d] 不是对象' % idx)
            continue
        site = os.path.abspath(str(rec.get('site') or ''))
        target = rec.get('target')
        if site in seen_sites:
            issues.append('links 入口重复：' + site)
        seen_sites.add(site)
        if site not in allowed:
            issues.append('links 含超出本次参数的入口：' + site)
            continue
        if not isinstance(target, str) or os.path.realpath(allowed[site]) != os.path.realpath(target):
            issues.append('links 目标与当前配置不一致：' + site)
        if not isinstance(rec.get('created'), bool):
            issues.append('links[%d] 的 created 标记无效' % idx)
    entries = manifest.get('entries')
    if not isinstance(entries, list):
        issues.append('manifest 缺 entries 列表')
        entries = []
    seen_origins = set()
    seen_stored = set()
    missing = []
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            issues.append('entries[%d] 不是对象' % idx)
            continue
        origin = os.path.abspath(str(entry.get('origin') or ''))
        stored = entry.get('stored')
        expected = entry.get('expected_link')
        if origin in seen_origins:
            issues.append('entries 原路径重复：' + origin)
        seen_origins.add(origin)
        if origin not in allowed:
            issues.append('entries 含超出本次参数的路径：' + origin)
        elif not isinstance(expected, str) or os.path.realpath(allowed[origin]) != os.path.realpath(expected):
            issues.append('entries 预期链接与当前配置不一致：' + origin)
        if not isinstance(stored, str) or not stored or stored != os.path.basename(stored)                 or stored in ('.', '..') or stored in seen_stored:
            issues.append('entries[%d] 的 stored 不是备份内单文件名：' + repr(stored))
            continue
        seen_stored.add(stored)
        path = os.path.join(backup, stored)
        if not os.path.lexists(path):
            missing.append(stored)
    if missing:
        issues.append('备份件缺失（拒绝回滚，未改动任何链接）：' + '、'.join(missing))
    return issues


def do_restore(root, home, extras, legacy, specs, backup_arg):
    if not backup_arg:
        print('[REFUSE] restore 需要 --backup 指向含 manifest.json 的备份目录。')
        return EXIT_REFUSE
    backup = os.path.abspath(os.path.expanduser(backup_arg))
    mpath = os.path.join(backup, 'manifest.json')
    if not os.path.isfile(mpath):
        print('[REFUSE] 备份目录不含 manifest.json：' + backup)
        return EXIT_REFUSE
    try:
        with open(mpath, 'r', encoding='utf-8') as fh:
            manifest = json.load(fh)
    except (OSError, ValueError) as exc:
        print('[REFUSE] manifest 无法读取：' + str(exc))
        return EXIT_REFUSE
    allowed = dict((os.path.abspath(s['site']), s['target']) for s in specs)
    # 仅显式还原旧备份时识别历史记录。安装与检查不再管理旧拆解目录。
    if legacy and isinstance(manifest, dict) and manifest.get('version') == 2:
        old = os.path.join(legacy, '视频风格拆解与入库全流程')
        if within(old, legacy) and not os.path.islink(old):
            for item in ('SKILL.md', 'tools', 'templates', 'examples', '视频风格拆解与入库全流程.md'):
                allowed[os.path.join(old, item)] = os.path.join(root, 'video-style-analysis', item)
    issues = restore_manifest_issues(root, backup, manifest, allowed)
    if issues:
        print_issues('REFUSE', issues)
        print('结论：未做任何改动。使用与原 install 相同的 --home/--extra/--legacy-root 再试。')
        return EXIT_REFUSE
    entries = manifest.get('entries') or []
    links = manifest.get('links') or []
    if not entries and not any(rec.get('created') for rec in links):
        print('备份中没有需要回滚的条目，无事可做。')
        return EXIT_OK
    show_head(root, home, extras, legacy)
    journal = []
    skipped = []
    restored = 0
    removed = 0
    restored_origins = set()
    log = []
    try:
        for entry in reversed(entries):
            origin = entry['origin']
            stored = os.path.join(backup, entry['stored'])
            expected = entry['expected_link']
            if os.path.islink(origin):
                if os.path.realpath(origin) != os.path.realpath(expected):
                    skipped.append(origin + '（当前链接指向 ' + os.readlink(origin) + '）')
                    continue
                os.unlink(origin)
                journal.append(('unlink', origin, expected))
            elif os.path.lexists(origin):
                skipped.append(origin + '（已被外部改动，原地保留）')
                continue
            move_away(stored, origin)
            journal.append(('move', stored, origin))
            restored += 1
            restored_origins.add(origin)
            log.append('[RESTORE] ' + origin)
        for rec in reversed(links):
            if not rec['created']:
                continue
            site = rec['site']
            if site in restored_origins or not os.path.lexists(site):
                continue
            if os.path.islink(site) and os.path.realpath(site) == os.path.realpath(rec['target']):
                os.unlink(site)
                journal.append(('added', site, rec['target']))
                removed += 1
                log.append('[REMOVE] ' + site + '（本次安装新建的链接）')
            else:
                skipped.append(site + '（当前内容不是本次安装创建的链接，保留）')
        manifest.setdefault('restore_log', []).extend(log)
        manifest['state'] = 'restored'
        manifest['restored_at'] = time.strftime('%Y-%m-%d %H:%M:%S')
        atomic_write_json(mpath, manifest)
    except Exception as exc:
        rollback(journal, backup, manifest)
        print('[FAIL] restore 失败，已尽量回滚：' + str(exc))
        return EXIT_ROLLBACK
    for line in log:
        print(line)
    for item in skipped:
        print('[SKIP] ' + item)
    print('已还原 ' + str(restored) + ' 项、移除本次新建链接 ' + str(removed) + ' 条，跳过 ' + str(len(skipped)) + ' 项；备份目录保留在 ' + backup)
    return EXIT_FAIL if skipped else EXIT_OK


def main(argv=None):
    parser = argparse.ArgumentParser(prog='manage.py', description='四视频技能统一安装器')
    parser.add_argument('--home', default=os.path.expanduser('~'), help='用户主目录（缺省当前用户）')
    parser.add_argument('--extra', action='append', default=[], help='额外注册的技能目录，可重复')
    parser.add_argument('--legacy-root', default=None, help='旧路径兼容根目录（缺省不碰旧路径）')
    sub = parser.add_subparsers(dest='cmd')
    sub.add_parser('plan', help='只读展示将要做什么')
    s_install = sub.add_parser('install', help='备份并建立链接')
    s_install.add_argument('--backup', default=None, help='新建的备份目录（必须不存在）')
    s_check = sub.add_parser('check', help='校验链接与技能完整性')
    s_check.add_argument('--write-test', action='store_true', help='逐入口轮流写入互见测试并清理')
    s_restore = sub.add_parser('restore', help='按备份清单回滚')
    s_restore.add_argument('--backup', default=None, help='install 时生成的备份目录')
    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_help()
        return EXIT_OK
    root = repo_root()
    home = os.path.abspath(os.path.expanduser(args.home))
    extras = [os.path.abspath(os.path.expanduser(x)) for x in args.extra]
    legacy = os.path.abspath(os.path.expanduser(args.legacy_root)) if args.legacy_root else None
    specs = build_specs(root, home, extras, legacy)
    if args.cmd == 'plan':
        return do_plan(root, home, extras, legacy, specs)
    if args.cmd == 'install':
        return do_install(root, home, extras, legacy, specs, args.backup)
    if args.cmd == 'check':
        return do_check(root, home, extras, legacy, specs, args.write_test)
    return do_restore(root, home, extras, legacy, specs, args.backup)


if __name__ == '__main__':
    sys.exit(main())
