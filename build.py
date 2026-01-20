#!/usr/bin/env python3
# ^^ lol won't work on win32 anyway...

from pathlib import Path
import os
import subprocess
from zipfile import ZipFile
import tarfile
import shutil
import urllib.request
import hashlib
from argparse import ArgumentParser
from glob import glob

#### LIBRARY

def run_check(*cmd, logtag=None):
    if logtag is not None:
        with (LOGDIR / (logtag + '.log')).open('ab') as f:
            subprocess.run(cmd, check=True, stdout=f, stderr=f)
    else:
        subprocess.run(cmd, check=True)

def mkdir_p(d):
    Path(d).mkdir(parents=True, exist_ok=True)

def rm_f(p):
    Path(p).unlink(missing_ok=True)

def rm_rf(d):
    shutil.rmtree(d)

def download(url, filepath):
    urllib.request.urlretrieve(url, filepath)

def verify(filepath, sha256):
    BUFSIZE = 65536

    h = hashlib.sha256()

    with open(filepath, 'rb') as f:
        while True:
            data = f.read(BUFSIZE)
            if not data:
                break

            h.update(data)

    d = h.hexdigest()
    if d != sha256:
        raise Exception(f'Hash mismatch on {filepath}, expected {sha256}, got {d}')

def extractzip(zipfile, destdir):
    zipfile_basename = Path(zipfile).stem
    if Path(zipfile_basename).suffix == '.tar':
        zipfile_basename = Path(zipfile_basename).stem

    if Path(zipfile).suffix == '.zip':
        with ZipFile(zipfile, 'r') as z:
            names = dict()
            for n in z.namelist():
                if n.endswith('/'):
                    continue

                if n.startswith(zipfile_basename + '/'):
                    names[n[len(zipfile_basename)+1:]] = n
                elif n.startswith('/' + zipfile_basename + '/'):
                    names[n[len(zipfile_basename)+2:]] = n
                else:
                    names[n] = n

            for target, src in names.items():
                destfile = Path(destdir) / Path(target)
                mkdir_p(destfile.parent)
                with destfile.open('wb') as t:
                    with z.open(src, 'r') as s:
                        t.write(s.read())
    else:
        with tarfile.open(zipfile, 'r') as z:
            names = dict()
            for i in z.getmembers():
                if not i.isfile():
                    continue

                n = i.name
                if n.startswith(zipfile_basename + '/'):
                    names[n[len(zipfile_basename)+1:]] = n
                elif n.startswith('/' + zipfile_basename + '/'):
                    names[n[len(zipfile_basename)+2:]] = n
                else:
                    names[n] = n

            for target, src in names.items():
                destfile = Path(destdir) / Path(target)
                mkdir_p(destfile.parent)
                with destfile.open('wb') as t:
                    t.write(z.extractfile(src).read())

def make_stamp(modulename):
    (STAMPDIR / (modulename + '.stamp')).touch()

def check_stamp(modulename):
    return (STAMPDIR / (modulename + '.stamp')).exists()

def prepare_build(modulename, url, checksum, patches=[], filename=''):
    if len(filename) > 0:
        download_filename=filename
    else:
        download_filename = url[url.rindex('/') + 1:]

    download_path = Path(DOWNLOADDIR / download_filename)

    if not download_path.exists():
        print(f'Downloading {modulename}: {download_filename}...')
        download(url, download_path)

    print(f'Verifying {download_filename}...')
    verify(download_path, checksum)

    print(f'Preparing to build {modulename}...')
    rm_rf(TMPDIR)
    mkdir_p(TMPDIR)
    rm_f(LOGDIR / (modulename + '.log'))

    print(f'Extracting {download_filename}...')
    mkdir_p(TMPDIR / 'src')
    mkdir_p(TMPDIR / 'build')
    extractzip(download_path, TMPDIR / 'src')

    for p in patches:
        print(f'Applying {p}...')
        run_check(PREFIX / 'bin' / 'pitch.exe', '--directory='+str(TMPDIR / 'src'), '-p1', '--input='+str(SCRIPTDIR / 'patches' / p))

def copy_licenses(modulename, srcdir):
    print('Copying license files...')

    licensedir = PREFIX / 'licenses' / modulename

    licensefiles = glob(str(srcdir / 'README*')) + glob(str(srcdir / 'LICENSE*')) + glob(str(srcdir / 'COPYING*'))
    for f in licensefiles:
        mkdir_p(licensedir)
        shutil.copy(f, licensedir)

def build_qtbase(url, checksum, configureargs=[], patches=[], filename=''):
    if check_stamp('qtbase'):
        print(f'Skipping qtbase (already installed)')
        return

    prepare_build('qtbase', url, checksum, patches, filename)

    print(f'Building qtbase...')
    os.chdir(TMPDIR / 'build')
    run_check(*([TMPDIR / 'src' / 'configure.bat',
                    '-release',
                    '-force-debug-info',
                    '-pkg-config',
                    '-opensource',
                    '-confirm-license',
                    '-prefix', str(PREFIX),
                    '-platform', 'win32-msvc'] + configureargs), logtag='qtbase')
    run_check('jom', logtag='qtbase')
    run_check('jom', 'install', logtag='qtbase')

    copy_licenses('qtbase', TMPDIR / 'src')

    make_stamp('qtbase')
    os.chdir(BASEDIR)

def build_qtmodule(name, url, checksum, patches=[], filename=''):
    if check_stamp(name):
        print(f'Skipping {name} (already installed)')
        return

    prepare_build(name, url, checksum, patches=patches, filename=filename)

    print(f'Building {name}...')
    os.chdir(TMPDIR / 'build')
    run_check('qmake', TMPDIR / 'src' / (name + '.pro'), logtag=name)
    run_check('jom', logtag=name)
    run_check('jom', 'install', logtag=name)

    copy_licenses(name, TMPDIR / 'src')

    make_stamp(name)
    os.chdir(BASEDIR)

def build_cmake(name, url, checksum, configureparams=[], patches=[], filename=''):
    if check_stamp(name):
        print(f'Skipping {name} (already installed)')
        return

    prepare_build(name, url, checksum, patches=patches, filename=filename)

    print(f'Building {name}...')
    os.chdir(TMPDIR / 'build')
    run_check(*(['cmake', TMPDIR / 'src',
                 '-DCMAKE_GENERATOR_PLATFORM=x64',
                 '-DCMAKE_INSTALL_PREFIX=' + str(PREFIX),
                 '-DCMAKE_BUILD_TYPE=RelWithDebInfo'
                ] + configureparams),
              logtag=name)
    run_check('cmake', '--build', '.', '--config', 'RelWithDebInfo', logtag=name)
    run_check('cmake', '--install', '.', '--config', 'RelWithDebInfo', logtag=name)

    copy_licenses(name, TMPDIR / 'src')

    make_stamp(name)
    os.chdir(BASEDIR)

def build_copy(name, url, checksum, copymap):
    if check_stamp(name):
        print(f'Skipping {name} (already installed)')
        return

    prepare_build(name, url, checksum)

    print(f'Installing {name}...')

    for target, source in copymap.items():
        src = TMPDIR / 'src' / Path(source)
        target = PREFIX / Path(target)

        mkdir_p(target.parent)

        if src.is_dir():
            shutil.copytree(src, target)
        else:
            shutil.copy(src, target)

    copy_licenses(name, TMPDIR / 'src')

    make_stamp(name)

def build_dll_custom(name, url, checksum, dllname, cflags = [], sources = [], dist_includes = [], build_includes = [], def_file = None, renamed_files = dict(), implibname = None):
    if check_stamp(name):
        print(f'Skipping {name} (already installed)')
        return

    prepare_build(name, url, checksum)

    print(f'Building {name}...')

    for dst, src in renamed_files.items():
        shutil.move(TMPDIR / 'src' / Path(src), TMPDIR / 'src' / Path(dst))

    build_includes_cflags = ['-I' + str(TMPDIR / 'src' / Path(i)) for i in build_includes ]

    os.chdir(TMPDIR / 'build')
    objs = []
    for filename in sources:
        c = TMPDIR / 'src' / Path(filename)
        obj = TMPDIR / 'build' / Path(filename).with_suffix('.obj')

        mkdir_p(obj.parent)
        run_check(*(['cl', '-nologo'] + cflags + build_includes_cflags + ['-c', '-Fo'+str(obj), str(c)]), logtag=name)

        objs.append(obj)

    if implibname is None:
        implibname = dllname

    dllpath = TMPDIR / 'build' / (dllname + '.dll')
    libpath = TMPDIR / 'build' / (implibname + '.lib')

    linkargs = [ '/link', '/implib:' + str(libpath) ]

    if def_file is not None:
        linkargs.append('/def:' + str(TMPDIR / 'src' / Path(def_file)))

    run_check(*(['cl', '-nologo', '-LD', '-Fe'+str(dllpath)] + objs + linkargs), logtag=name)

    mkdir_p(PREFIX / 'bin')
    mkdir_p(PREFIX / 'lib')
    mkdir_p(PREFIX / 'include')
    shutil.copyfile(dllpath, PREFIX / 'bin' / dllpath.name)
    shutil.copyfile(libpath, PREFIX / 'lib' / libpath.name)

    includedir = PREFIX / 'include' / name
    for incl in dist_includes:
        if (TMPDIR / 'src' / Path(incl)).is_dir():
            shutil.copytree(TMPDIR / 'src' / Path(incl), includedir / Path(incl).name, dirs_exist_ok=True)
        else:
            shutil.copyfile(TMPDIR / 'src' / Path(incl), includedir / Path(incl).name)

    # generate pkg-config file
    pc = f'Name: {name}\r\n'
    pc += f'Description: {name}\r\n'
    pc += f'Version: FIXME\r\n'
    pc += f'Libs: -l{implibname}\r\n'
    pc += f'Cflags: -I{includedir}\r\n'
    pcdir = PREFIX / 'lib' / 'pkgconfig'
    mkdir_p(pcdir)
    (pcdir / f'{name}.pc').write_text(pc)

    copy_licenses(name, TMPDIR / 'src')

    make_stamp(name)
    os.chdir(BASEDIR)

def build_exe_custom(name, url, checksum, exename, cflags = [], sources = []):
    if check_stamp(name):
        print(f'Skipping {name} (already installed)')
        return

    prepare_build(name, url, checksum)

    print(f'Building {name}...')

    os.chdir(TMPDIR / 'build')
    objs = []
    for filename in sources:
        c = TMPDIR / 'src' / Path(filename)
        obj = TMPDIR / 'build' / Path(filename).with_suffix('.obj')

        mkdir_p(obj.parent)
        run_check(*(['cl', '-nologo'] + cflags + ['-c', '-Fo'+str(obj), str(c)]), logtag=name)

        objs.append(obj)

    exepath = TMPDIR / 'build' / (exename + '.exe')

    run_check(*(['cl', '-nologo', '-Fe'+str(exepath)] + objs + ['/link' '/subsystem:console']), logtag=name)

    mkdir_p(PREFIX / 'bin')
    shutil.copyfile(exepath, PREFIX / 'bin' / exepath.name)

    copy_licenses(name, TMPDIR / 'src')

    make_stamp(name)
    os.chdir(BASEDIR)

#### SETUP

ap = ArgumentParser()
ap.add_argument('--dir', help='target directory', default=os.path.dirname(os.path.abspath(__file__)))
ap.add_argument('--noverifyssl', help='skip SSL/TLS certificate validation', action='store_true')

args = ap.parse_args()

if args.noverifyssl:
    # HACK skip SSL checks failing on win7
    import ssl
    ssl._create_default_https_context = ssl._create_unverified_context


SCRIPTDIR = Path(os.path.dirname(os.path.abspath(__file__)))
BASEDIR = Path(args.dir)
PREFIX = BASEDIR / 'usr'
TMPDIR = BASEDIR / 'build-tmp'
DOWNLOADDIR = BASEDIR / 'download'
LOGDIR = BASEDIR / 'log'
STAMPDIR = BASEDIR / 'stamps'

mkdir_p(PREFIX)
mkdir_p(TMPDIR)
mkdir_p(DOWNLOADDIR)
mkdir_p(LOGDIR)
mkdir_p(STAMPDIR)

os.environ['PATH'] = str(PREFIX / 'bin') + ';' + os.environ['PATH']
os.environ['INCLUDE'] = str(PREFIX / 'include') + ';' + os.environ['INCLUDE']
os.environ['LIBPATH'] = str(PREFIX / 'lib') + ';' + os.environ['LIBPATH']
os.environ['LIB'] = str(PREFIX / 'lib') + ';' + os.environ['LIB']

#### BUILD

(BASEDIR / 'vars.bat').write_text('''@echo off
set PATH=%~dp0usr\\bin;%PATH%
set INCLUDE=%~dp0usr\\include;%INCLUDE%
set LIBPATH=%~dp0usr\\lib;%LIBPATH%
set LIB=%~dp0usr\\lib;%LIB%
''')

build_copy('jom',
                'https://download.qt.io/official_releases/jom/jom_1_1_3.zip',
                '128fdd846fe24f8594eed37d1d8929a0ea78df563537c0c1b1861a635013fff8',
           { 'bin/jom.exe': 'jom.exe' })

build_copy('patch',
                'https://downloads.sourceforge.net/project/unxutils/unxutils/current/UnxUtils.zip',
                'b8c694072723a417194022a2ba265750eec61e15d1725e39449df1763e224b45',
           { 'bin/pitch.exe': 'usr/local/wbin/patch.exe' }) # anything named 'patch.exe' will require admin rights unless carrying a manifest saying otherwise

build_copy('cmake',
                'https://github.com/Kitware/CMake/releases/download/v3.31.10/cmake-3.31.10-windows-x86_64.zip',
                '13d1a463d7130df5339baedd63d8ae990aaf385062b2f42f372796143ae94086',
           { 'bin/cmake.exe': 'bin/cmake.exe',
             'bin/cmake-gui.exe': 'bin/cmake-gui.exe',
             'bin/cmcldeps.exe': 'bin/cmcldeps.exe',
             'bin/cpack.exe': 'bin/cpack.exe',
             'bin/ctest.exe': 'bin/ctest.exe',
             'share/cmake-3.31': 'share/cmake-3.31' })

build_exe_custom('pkg-config',
                'https://github.com/skeeto/u-config/releases/download/v0.34.0/u-config-0.34.0.tar.gz',
                'c6dfbc1b9488e5fdd4a499a3c5f7b968c7d891352f9be754c90ab9eaa805ae3e',
                exename='pkg-config',
                cflags=['/GS-', '/O2', '/Os'],
                sources=['main_msvc.c'])

build_qtbase('https://download.qt.io/archive/qt/5.15/5.15.18/submodules/qtbase-everywhere-opensource-src-5.15.18.zip',
                'b7218518b03f42a3dde075f27bfdef30e236b95f6aae58db763f4453f5ce6e7d',
             [  '-no-opengl',
                '-no-iconv',
                '-no-dbus',
                '-no-icu',
                '-no-fontconfig',
                '-no-freetype',
                '-no-harfbuzz',
                '-optimize-size',
                '-shared',
                '-no-openssl',
                '-feature-schannel' ],
             patches=['kde-qt-5.15.18.patch', 'qt5-qmutex-no-tsan.patch', 'qt5-qpluginloader-load-hints.patch', 'qt5-icon-names.patch'],
             filename='qtbase-everywhere-src-5.15.18.zip')

build_qtmodule('qttools',           'https://download.qt.io/archive/qt/5.15/5.15.18/submodules/qttools-everywhere-opensource-src-5.15.18.zip',
                                    '433dd40cca82d0e9e5eb8849c65c8536950336ba1c6f56f441bc001a71bcfc2a',
                                    filename='qttools-everywhere-src-5.15.18.zip')
build_qtmodule('qtsvg',             'https://download.qt.io/archive/qt/5.15/5.15.18/submodules/qtsvg-everywhere-opensource-src-5.15.18.zip',
                                    '51e79736446896f264823436e38ff55b27d159d8c27b5d6601662cff381a44a9',
                                    filename='qtsvg-everywhere-src-5.15.18.zip')
build_qtmodule('qtwinextras',       'https://download.qt.io/archive/qt/5.15/5.15.18/submodules/qtwinextras-everywhere-opensource-src-5.15.18.zip',
                                    '4cec77c0f3aa36e08d21ea2a2356ca1e66113eaecafa3f815274bbdfcf0cbad0',
                                    filename='qtwinextras-everywhere-src-5.15.18.zip')
build_qtmodule('qttranslations',    'https://download.qt.io/archive/qt/5.15/5.15.18/submodules/qttranslations-everywhere-opensource-src-5.15.18.zip',
                                    '6a5ccae1244df6f186ca91183f187ab62148227a35298bf71781ad7b06c1c0dc',
                                    filename='qttranslations-everywhere-src-5.15.18.zip')

build_cmake('libflac',         'https://ftp.osuosl.org/pub/xiph/releases/flac/flac-1.4.3.tar.xz',
                               '6c58e69cd22348f441b861092b825e591d0b822e106de6eb0ee4d05d27205b70',
                               ['-DWITH_OGG=OFF', '-DBUILD_SHARED_LIBS=ON'])

build_dll_custom('lame',      'https://downloads.sourceforge.net/project/lame/lame/3.100/lame-3.100.tar.gz',
                              'ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e',
                dllname = 'libmp3lame', # the DEF file says libmp3lame.dll,
                implibname = 'mp3lame', # but we want to link with -lmp3lame like on unix
                cflags = [ '-O2', '-MD', '-fp:precise', '-DHAVE_CONFIG_H', '-DHAVE_MPGLIB' ],
                renamed_files = { 'include/config.h': 'configMS.h' },
                sources = [ 'libmp3lame/bitstream.c',
                            'libmp3lame/encoder.c',
                            'libmp3lame/fft.c',
                            'libmp3lame/gain_analysis.c',
                            'libmp3lame/id3tag.c',
                            'libmp3lame/lame.c',
                            'libmp3lame/newmdct.c',
                            'libmp3lame/psymodel.c',
                            'libmp3lame/quantize.c',
                            'libmp3lame/quantize_pvt.c',
                            'libmp3lame/set_get.c',
                            'libmp3lame/vbrquantize.c',
                            'libmp3lame/reservoir.c',
                            'libmp3lame/tables.c',
                            'libmp3lame/takehiro.c',
                            'libmp3lame/util.c',
                            'libmp3lame/mpglib_interface.c',
                            'libmp3lame/VbrTag.c',
                            'libmp3lame/version.c',
                            'libmp3lame/presets.c',
                            'libmp3lame/vector/xmm_quantize_sub.c',
                            'mpglib/common.c',
                            'mpglib/dct64_i386.c',
                            'mpglib/decode_i386.c',
                            'mpglib/layer1.c',
                            'mpglib/layer2.c',
                            'mpglib/layer3.c',
                            'mpglib/tabinit.c',
                            'mpglib/interface.c' ],
                dist_includes = [ 'include/lame.h' ],
                build_includes = [ 'include', 'libmp3lame', 'mpglib' ],
                def_file = 'include/lame.def')

build_cmake('openal', 'https://openal-soft.org/openal-releases/openal-soft-1.19.1.tar.bz2',
                      '5c2f87ff5188b95e0dc4769719a9d89ce435b8322b4478b95dd4b427fe84b2e9')
