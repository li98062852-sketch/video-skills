#!/usr/bin/env python3
'''manage.py 的隔离回归测试：只在临时目录里搭假 HOME、假仓库与假旧路径，
绝不读写真实技能安装；默认用系统临时目录，--root 可指定其它目录。'''

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MANAGE = os.path.join(HERE, 'manage.py')
SKILLS = ('creator-top10-download', 'video-style-analysis', 'video-topic-planning', 'video-pipeline')
EXTRA_FILES = {
    'creator-top10-download': ('scripts/check_env.py', 'scripts/record_lesson.py', 'references/lessons-learned.md',
                      'scripts/bili_top10.py', 'scripts/download_list.py', 'references/douyin.md'),
    'video-style-analysis': ('templates/规范简版.md', 'templates/theme.json', 'templates/评分表模板.md', 'templates/逐秒表模板.md',
                      'tools/vsa.py', 'templates/规范完整.md', 'templates/组件动效清单.md',
                             'templates/候选骨架.json', 'examples/示例候选.md',
                             '视频风格拆解与入库全流程.md'),
    'video-topic-planning': ('assets/标准内容单模板.md',),
    'video-pipeline': ('verify.sh', '分段制作规范.md', '视觉规范模板.md', '配音与预检.md',
                       '工具/增量渲染.py', '工具/素材索引.py', '工具/风格执行.py', '工具/风格场景.py',
                       '工具/风格验收.py', '组件库/comp_lib/theme.py', '组件库/comp_lib/fonts.py', '工具/教学示例.json',
                      'PIPELINE.md', 'tools/时间轴.py', 'tools/环境预检.py', 'tools/视觉验收.py',
                       'tools/新片配音.py', 'styles/README.md', '组件库/comp_lib/__init__.py',
                       '组件库/registry/components.json'),
}
FAILS = []


def note(name, ok, info=''):
    if ok:
        print('PASS ' + name)
    else:
        print('FAIL ' + name + (('｜' + info) if info else ''))
        FAILS.append(name)


def wf(path, text='x\n'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(text)


def make_repo(base):
    repo = os.path.join(base, 'repo')
    os.makedirs(os.path.join(repo, 'scripts'))
    shutil.copy2(MANAGE, os.path.join(repo, 'scripts', 'manage.py'))
    for skill in SKILLS:
        wf(os.path.join(repo, skill, 'SKILL.md'),
           '---\nname: %s\ndescription: selftest\n---\n' % skill)
        for rel in EXTRA_FILES[skill]:
            wf(os.path.join(repo, skill, rel))
    for slug in ('a-black-boldcut', 'b-cream-cards', 'grid-black-ai', 'yeli-ink-paper',
                 'yeli-ink-dark', 'evidence-card-flow', 'evidence-card-flow-spec'):
        wf(os.path.join(repo, 'video-pipeline/styles', slug + '.md'))
    wf(os.path.join(repo, '四个视频Skill使用指南.md'), 'guide\n')
    return repo


def make_repo_missing(base, skill, rel):
    repo = make_repo(base)
    os.unlink(os.path.join(repo, skill, rel))
    return repo


def make_home(base, name='home'):
    home = os.path.join(base, name)
    for d in ('.codex/skills', '.workbuddy/skills', '.dsh/skills'):
        os.makedirs(os.path.join(home, d), exist_ok=True)
    return home


def make_legacy(base):
    legacy = os.path.join(base, 'legacy')
    for skill in SKILLS[:3]:
        wf(os.path.join(legacy, 'skills', skill, 'SKILL.md'),
           '---\nname: %s\ndescription: legacy\n---\n' % skill)
    pipe = os.path.join(legacy, '视频制作全流程')
    wf(os.path.join(pipe, 'PIPELINE.md'))
    for marker in ('工具', '组件库', 'styles'):
        os.makedirs(os.path.join(pipe, marker), exist_ok=True)
    partial = os.path.join(legacy, '视频风格拆解与入库全流程')
    wf(os.path.join(partial, 'SKILL.md'),
       '---\nname: video-style-analysis\ndescription: legacy\n---\n')
    wf(os.path.join(partial, '视频风格拆解与入库全流程.md'))
    wf(os.path.join(partial, 'v0.3验证报告.md'), 'report\n')
    for sub, marker in (('tools', 'tools/vsa.py'), ('templates', 'templates/候选骨架.json'),
                        ('examples', 'examples/示例候选.md')):
        wf(os.path.join(partial, marker))
    wf(os.path.join(legacy, '四个视频Skill使用指南.md'))
    return legacy


def run(repo, args):
    cmd = [sys.executable, '-B', os.path.join(repo, 'scripts', 'manage.py')] + list(args)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return proc.returncode, proc.stdout + proc.stderr


def links(path):
    found = []
    for dirpath, dirnames, filenames in os.walk(path):
        for name in dirnames + filenames:
            p = os.path.join(dirpath, name)
            if os.path.islink(p):
                found.append(p)
    return found


def probes(path):
    found = []
    for dirpath, dirnames, filenames in os.walk(path):
        for name in filenames:
            if name.startswith('.sync-probe'):
                found.append(os.path.join(dirpath, name))
    return found


def has_any(path, name):
    return any(p.endswith(name) for p in links(path))


def s_core(base):
    repo = make_repo(base)
    home = make_home(base)
    rc, out = run(repo, ['--home', home, 'plan'])
    note('plan 只读且未建链接', rc == 0 and not links(home), out)
    rc, out = run(repo, ['--home', home, 'install'])
    note('install 缺 --backup 被拒绝', rc == 2, out)
    rc, out = run(repo, ['--home', home, 'install', '--backup', os.path.join(base, 'bak1')])
    note('install 建成 12 条链接', rc == 0 and len(links(home)) == 12, out)
    rc, out = run(repo, ['--home', home, 'install', '--backup', os.path.join(base, 'bak2')])
    note('重复 install 幂等且不新建备份',
         rc == 0 and not os.path.exists(os.path.join(base, 'bak2')), out)
    rc, out = run(repo, ['--home', home, 'check'])
    note('check 通过', rc == 0, out)
    rc, out = run(repo, ['--home', home, 'check', '--write-test'])
    note('check --write-test 通过且无残留', rc == 0 and not probes(repo) and not probes(home), out)
    os.unlink(os.path.join(home, '.codex/skills/video-pipeline'))
    rc, out = run(repo, ['--home', home, 'check'])
    note('断链被 check 发现', rc == 1, out)
    rc, out = run(repo, ['--home', home, 'install', '--backup', os.path.join(base, 'bak3')])
    note('install 修复断链', rc == 0, out)
    rc, out = run(repo, ['--home', home, 'check'])
    note('修复后 check 通过', rc == 0, out)


def s_deps(base):
    repo = make_repo_missing(base, 'creator-top10-download', 'scripts/download_list.py')
    home = make_home(base)
    rc, out = run(repo, ['--home', home, 'plan'])
    note('依赖缺失时 plan 拒绝', rc == 2 and '缺依赖' in out and not links(home), out)
    bak = os.path.join(base, 'bak')
    rc, out = run(repo, ['--home', home, 'install', '--backup', bak])
    note('依赖缺失时 install 拒绝且不建备份', rc == 2 and not links(home) and not os.path.exists(bak), out)


def s_styles(base):
    repo = make_repo(base)
    home = make_home(base)
    styles = os.path.join(repo, 'video-pipeline/styles')
    doc = os.path.join(styles, 'yeli-ink-paper.md')
    wf(os.path.join(base, 'private.png'))
    os.symlink(os.path.join(base, 'private.png'), os.path.join(styles, 'link.png'))
    for ref in ('builtin/paper.svg', '参见 second-by-second/说明.md', '![图](link.png)',
                '![图](../../../private.png)', '见 `/Users/demo/图.jpg`'):
        wf(doc, ref)
        rc, out = run(repo, ['--home', home, 'plan'])
        note('拒绝风格外部或缺失引用 ' + ref, rc == 2 and 'yeli-ink-paper.md' in out, out)
    os.unlink(os.path.join(styles, 'link.png'))
    wf(doc, '[规范](evidence-card-flow-spec.md#demo)')
    rc, out = run(repo, ['--home', home, 'plan'])
    note('包内风格链接通过', rc == 0, out)
    os.unlink(os.path.join(styles, 'grid-black-ai.md'))
    rc, out = run(repo, ['--home', home, 'plan'])
    note('拒绝缺失内置风格', rc == 2 and 'grid-black-ai.md' in out, out)


def s_write(base):
    repo = make_repo(base)
    home = make_home(base)
    rc, out = run(repo, ['--home', home, 'install', '--backup', os.path.join(base, 'bak')])
    note('写入测试前置安装', rc == 0, out)
    site = os.path.join(home, '.dsh/skills/video-topic-planning')
    os.unlink(site)
    os.symlink(os.path.join(repo, 'video-style-analysis'), site)
    rc, out = run(repo, ['--home', home, 'check', '--write-test'])
    note('错链时 check 失败且不写目标',
         rc == 1 and not probes(repo) and '链接指向不一致' in out, out)


def prepare_case(base, name, wrong_name=None):
    d = os.path.join(base, name)
    repo = make_repo(d)
    home = make_home(d)
    wf(os.path.join(home, '.codex/skills/creator-top10-download/SKILL.md'),
       '---\nname: %s\ndescription: x\n---\n' % (wrong_name or 'creator-top10-download'))
    rc, out = run(repo, ['--home', home, 'install', '--backup', os.path.join(d, 'bak')])
    return d, repo, home, os.path.join(d, 'bak'), rc, out


def tamper_manifest(bak, mutate):
    path = os.path.join(bak, 'manifest.json')
    with open(path, 'r', encoding='utf-8') as fh:
        data = json.load(fh)
    mutate(data)
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)


def s_restore_guards(base):
    d, repo, home, bak, rc, out = prepare_case(base, 'g1')
    note('含真实目录时 install 成功', rc == 0 and len(links(home)) == 12, out)
    target = os.path.join(home, '.codex/skills/creator-top10-download')
    stored = os.path.join(bak, '01_creator-top10-download')
    note('备份件已生成', os.path.isdir(stored), stored)
    os.rename(stored, stored + '.hidden')
    rc, out = run(repo, ['--home', home, 'restore', '--backup', bak])
    note('备份件缺失时 restore 拒绝且不拆链接',
         rc == 2 and os.path.islink(target) and '备份件缺失' in out, out)
    os.rename(stored + '.hidden', stored)

    def trav(data):
        data['entries'][0]['stored'] = '../escape'
    tamper_manifest(bak, trav)
    rc, out = run(repo, ['--home', home, 'restore', '--backup', bak])
    note('stored 越界路径被拒绝且零改动',
         rc == 2 and os.path.islink(target) and 'stored' in out, out)

    def absolute(data):
        data['entries'][0]['stored'] = '/tmp/evil'
    tamper_manifest(bak, absolute)
    rc, out = run(repo, ['--home', home, 'restore', '--backup', bak])
    note('stored 绝对路径被拒绝', rc == 2 and os.path.islink(target), out)

    d2, repo2, home2, bak2, rc2, out2 = prepare_case(base, 'g2')
    def foreign(data):
        data['links'].append({'site': os.path.join(d2, 'foreign'), 'target': os.path.join(repo2, 'video-pipeline'), 'created': True})
    tamper_manifest(bak2, foreign)
    rc, out = run(repo2, ['--home', home2, 'restore', '--backup', bak2])
    note('links 含非法入口被拒绝', rc == 2 and '超出本次参数' in out, out)

    d3, repo3, home3, bak3, rc3, out3 = prepare_case(base, 'g3')
    def dup_entry(data):
        data['entries'].append(dict(data['entries'][0]))
    tamper_manifest(bak3, dup_entry)
    rc, out = run(repo3, ['--home', home3, 'restore', '--backup', bak3])
    note('重复条目被拒绝', rc == 2 and '重复' in out, out)

    d4, repo4, home4, bak4, rc4, out4 = prepare_case(base, 'g4')
    other = os.path.join(d4, 'other-home')
    make_home(d4, 'other-home')
    rc, out = run(repo4, ['--home', other, 'restore', '--backup', bak4])
    note('参数与备份不匹配时拒绝', rc == 2 and len(links(other)) == 0, out)

    d5, repo5, home5, bak5, rc5, out5 = prepare_case(base, 'g5', wrong_name='other-skill')
    note('其它技能目录被拒绝覆盖', rc5 == 2 and len(links(home5)) == 0, out5)

    d6 = os.path.join(base, 'g6')
    repo6 = make_repo(d6)
    home6 = make_home(d6)
    outside = os.path.join(d6, 'outside-pipeline')
    os.makedirs(outside)
    os.symlink(outside, os.path.join(home6, '.dsh/skills/video-pipeline'))
    rc, out = run(repo6, ['--home', home6, 'install', '--backup', os.path.join(d6, 'bak')])
    note('替换原有链接成功', rc == 0, out)
    rc, out = run(repo6, ['--home', home6, 'restore', '--backup', os.path.join(d6, 'bak')])
    back = os.path.join(home6, '.dsh/skills/video-pipeline')
    note('restore 还原为原链接', rc == 0 and os.path.islink(back) and os.readlink(back) == outside, out)


def s_legacy(base):
    repo = make_repo(base)
    home = make_home(base)
    legacy = make_legacy(base)
    bak = os.path.join(base, 'bak')
    rc, out = run(repo, ['--home', home, '--legacy-root', legacy, 'install', '--backup', bak])
    note('旧路径 install 成功',
         rc == 0 and os.path.islink(os.path.join(legacy, '视频制作全流程')), out)
    note('不接管旧拆解目录',
         not os.path.islink(os.path.join(legacy, '视频风格拆解与入库全流程', 'SKILL.md'))
         and not os.path.islink(os.path.join(legacy, '视频风格拆解与入库全流程')), '')
    note('历史验证报告保留',
         os.path.isfile(os.path.join(legacy, '视频风格拆解与入库全流程', 'v0.3验证报告.md'))
         and not os.path.islink(os.path.join(legacy, '视频风格拆解与入库全流程', 'v0.3验证报告.md')), '')
    rc, out = run(repo, ['--home', home, '--legacy-root', legacy, 'check'])
    note('旧路径 check 通过', rc == 0, out)
    # 模拟旧版备份中由安装器新建的一条链接，旧备份仍能按原参数还原。
    old_link = os.path.join(legacy, '视频风格拆解与入库全流程', 'examples')
    shutil.rmtree(old_link)
    target = os.path.join(repo, 'video-style-analysis', 'examples')
    os.symlink(target, old_link)
    def old_manifest(data):
        data['version'] = 2
        data['links'].append(dict(site=old_link, target=target, created=True))
    tamper_manifest(bak, old_manifest)
    rc, out = run(repo, ['--home', home, '--legacy-root', legacy, 'restore', '--backup', bak])
    note('旧路径 restore 成功', rc == 0 and len(links(home)) == 0, out)
    note('旧版备份可撤销历史链接', not os.path.lexists(old_link), out)
    note('旧目录恢复为真实目录',
         os.path.isdir(os.path.join(legacy, '视频制作全流程'))
         and not os.path.islink(os.path.join(legacy, '视频制作全流程'))
         and not os.path.islink(os.path.join(legacy, 'skills', 'creator-top10-download')), '')


def s_legacy_unknown(base):
    repo = make_repo(base)
    home = make_home(base)
    legacy = make_legacy(base)
    shutil.rmtree(os.path.join(legacy, '视频风格拆解与入库全流程'))
    wf(os.path.join(repo, 'other.md'))
    outside = os.path.join(repo, 'video-pipeline', 'rules.md')
    os.symlink('../other.md', outside)
    rc, out = run(repo, ['--home', home, 'plan'])
    note('拒绝指向技能外的符号链接', rc == 2 and 'rules.md' in out, out)
    os.unlink(outside)
    rc, out = run(repo, ['--home', home, '--legacy-root', legacy, 'install',
                         '--backup', os.path.join(base, 'first')])
    note('不重建已移除的旧拆解目录', rc == 0 and not os.path.exists(
         os.path.join(legacy, '视频风格拆解与入库全流程')), out)
    run(repo, ['--home', home, '--legacy-root', legacy, 'restore', '--backup', os.path.join(base, 'first')])
    os.unlink(os.path.join(legacy, 'skills', 'video-style-analysis', 'SKILL.md'))
    wf(os.path.join(legacy, 'skills', 'video-style-analysis', '其它工具.py'))
    rc, out = run(repo, ['--home', home, '--legacy-root', legacy, 'plan'])
    note('未知旧目录内容被拒绝', rc == 2 and '预期标记' in out and not links(home), out)
    rc, out = run(repo, ['--home', home, '--legacy-root', legacy, 'install',
                         '--backup', os.path.join(base, 'bak')])
    note('未知旧目录内容拒绝安装且零写入', rc == 2 and not links(home), out)


def s_rollback(base):
    repo = make_repo(base)
    home = make_home(base)
    block = os.path.join(home, '.workbuddy/skills')
    shutil.rmtree(block)
    wf(block, 'blocked\n')
    bak = os.path.join(base, 'bak')
    rc, out = run(repo, ['--home', home, 'install', '--backup', bak])
    note('中途失败以 3 退出', rc == 3 and len(links(home)) == 0, out)
    with open(os.path.join(bak, 'manifest.json'), 'r', encoding='utf-8') as fh:
        data = json.load(fh)
    note('manifest 可解析并记录 rolled_back', data.get('state') == 'rolled_back', '')


def main():
    parser = argparse.ArgumentParser(prog='test_manage.py')
    parser.add_argument('--root', default=None, help='测试根目录（缺省系统临时目录）')
    parser.add_argument('--clean', action='store_true', help='结束后删除测试根')
    args = parser.parse_args()
    root = os.path.abspath(args.root) if args.root else tempfile.mkdtemp(prefix='manage-selftest-')
    os.makedirs(root, exist_ok=True)
    print('测试根：' + root)
    for name, func in (('core', s_core), ('deps', s_deps), ('styles', s_styles), ('write', s_write),
                       ('restore-guards', s_restore_guards), ('legacy', s_legacy),
                       ('legacy-unknown', s_legacy_unknown), ('rollback', s_rollback)):
        sub = tempfile.mkdtemp(prefix=name + '-', dir=root)
        print('== ' + name)
        func(sub)
    if args.clean:
        shutil.rmtree(root, ignore_errors=True)
    if FAILS:
        print('TEST FAIL：' + str(len(FAILS)) + ' 项｜' + '、'.join(FAILS))
        return 1
    print('TEST PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
