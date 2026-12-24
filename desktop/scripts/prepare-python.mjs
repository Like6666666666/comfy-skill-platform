#!/usr/bin/env node
/**
 * Download a python-build-standalone runtime for the current or requested
 * target and install backend dependencies into it.
 *
 * On the matching host OS, pip installs dependencies directly. On Linux/macOS
 * hosts preparing a Windows runtime, binary wheels are downloaded for
 * win_amd64/cp311 and extracted into the Windows Python site-packages.
 * For a fully supported Windows build, use scripts/build-windows.ps1 on Windows.
 */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const args = process.argv.slice(2);
const targetArg = args.find((arg) => arg.startsWith('--target='))?.split('=')[1];
const archArg = args.find((arg) => arg.startsWith('--arch='))?.split('=')[1];

const target = targetArg || process.platform;
const arch = archArg || process.arch;
const desktopRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const resourcesDir = path.join(desktopRoot, 'resources');
const pythonDir = path.join(resourcesDir, 'python');
const extractDir = path.join(resourcesDir, 'extract');

function tripleFor(targetPlatform, targetArch) {
  if (targetPlatform === 'darwin') {
    return targetArch === 'arm64' ? 'aarch64-apple-darwin' : 'x86_64-apple-darwin';
  }
  if (targetPlatform === 'win32') {
    return 'x86_64-pc-windows-msvc';
  }
  if (targetPlatform === 'linux') {
    return 'x86_64-unknown-linux-gnu';
  }
  throw new Error(`Unsupported target platform: ${targetPlatform}`);
}

function assetPattern(triple) {
  const escaped = triple.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return new RegExp(`cpython-3\\.11\\.[0-9]+\\+[0-9]+-${escaped}-install_only\\.tar\\.gz$`);
}

function run(command, commandArgs, options = {}) {
  const result = spawnSync(command, commandArgs, {
    stdio: 'inherit',
    cwd: desktopRoot,
    ...options,
  });
  if (result.error) {
    throw result.error;
  }
  if (result.status !== 0) {
    throw new Error(`${command} ${commandArgs.join(' ')} failed with status ${result.status}`);
  }
}

async function download(url, destination) {
  const response = await fetch(url, { redirect: 'follow' });
  if (!response.ok) {
    throw new Error(`Download failed: ${response.status} ${response.statusText} ${url}`);
  }
  const buffer = Buffer.from(await response.arrayBuffer());
  fs.writeFileSync(destination, buffer);
}

async function resolveAssetUrl(pattern) {
  const repository = 'astral-sh/python-build-standalone';
  const apiUrl = `https://api.github.com/repos/${repository}/releases/latest`;
  const latestPageUrl = `https://github.com/${repository}/releases/latest`;

  try {
    const apiResponse = await fetch(apiUrl, {
      headers: { Accept: 'application/vnd.github+json' },
    });
    if (apiResponse.ok) {
      const release = await apiResponse.json();
      const asset = release.assets.find((item) => pattern.test(item.name));
      if (asset?.browser_download_url) {
        return asset.browser_download_url;
      }
    }
  } catch {
    // Anonymous GitHub API can be rate-limited; fall back to release HTML.
  }

  const latestResponse = await fetch(latestPageUrl, { redirect: 'follow' });
  if (!latestResponse.ok) {
    throw new Error(`Latest release page lookup failed: ${latestResponse.status}`);
  }

  const tagMatch = latestResponse.url.match(/\/tag\/([^/?#]+)/);
  if (!tagMatch) {
    throw new Error(`Could not parse latest release tag from ${latestResponse.url}`);
  }
  const tag = decodeURIComponent(tagMatch[1]);
  const expandedResponse = await fetch(
    `https://github.com/${repository}/releases/expanded_assets/${tag}`,
  );
  if (!expandedResponse.ok) {
    throw new Error(`Expanded assets lookup failed: ${expandedResponse.status}`);
  }

  const html = await expandedResponse.text();
  const hrefs = [...html.matchAll(/href="([^"]+)"/g)].map((match) => match[1]);
  const href = hrefs.find((candidate) => pattern.test(decodeURIComponent(candidate)));
  if (!href) {
    throw new Error(`No release asset matched ${pattern} for tag ${tag}`);
  }
  return new URL(href, 'https://github.com').toString();
}

function installCrossWindowsDependencies() {
  const requirements = path.join(desktopRoot, '..', 'backend', 'requirements.txt');
  const wheelsDir = path.join(resourcesDir, 'wheels');
  const sitePackages = path.join(pythonDir, 'Lib', 'site-packages');
  const hostPython = process.platform === 'win32' ? 'python' : 'python3';

  fs.rmSync(wheelsDir, { recursive: true, force: true });
  fs.mkdirSync(wheelsDir, { recursive: true });
  fs.mkdirSync(sitePackages, { recursive: true });

  run(hostPython, [
    '-m', 'pip', 'download',
    '--dest', wheelsDir,
    '--platform', 'win_amd64',
    '--python-version', '3.11',
    '--implementation', 'cp',
    '--abi', 'cp311',
    '--only-binary=:all:',
    '-r', requirements,
  ]);

  const wheels = fs.readdirSync(wheelsDir).filter((name) => name.endsWith('.whl'));
  if (wheels.length === 0) {
    throw new Error('No Windows wheels were downloaded');
  }

  const extractor = `
import sys, zipfile, pathlib
wheel = pathlib.Path(sys.argv[1])
destination = pathlib.Path(sys.argv[2])
destination.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(wheel) as archive:
    archive.extractall(destination)
`;

  for (const wheel of wheels) {
    run(hostPython, ['-c', extractor, path.join(wheelsDir, wheel), sitePackages]);
  }

  fs.rmSync(wheelsDir, { recursive: true, force: true });
}

async function main() {
  const triple = tripleFor(target, arch);
  const pattern = assetPattern(triple);
  console.log(`Preparing Python 3.11 runtime for ${target}/${arch} (${triple})`);

  const assetUrl = await resolveAssetUrl(pattern);
  const assetName = path.basename(new URL(assetUrl).pathname);

  fs.mkdirSync(resourcesDir, { recursive: true });
  fs.rmSync(pythonDir, { recursive: true, force: true });
  fs.rmSync(extractDir, { recursive: true, force: true });

  const archivePath = path.join(resourcesDir, assetName);
  console.log(`Downloading ${assetName}`);
  await download(assetUrl, archivePath);

  fs.mkdirSync(extractDir, { recursive: true });
  run('tar', ['-xzf', archivePath, '-C', extractDir]);

  const extractedPython = path.join(extractDir, 'python');
  if (!fs.existsSync(extractedPython)) {
    throw new Error(`Expected extracted runtime at ${extractedPython}`);
  }
  fs.renameSync(extractedPython, pythonDir);
  fs.rmSync(extractDir, { recursive: true, force: true });
  fs.rmSync(archivePath, { force: true });

  const pythonExecutable = target === 'win32'
    ? path.join(pythonDir, 'python.exe')
    : path.join(pythonDir, 'bin', 'python3');

  if (target === process.platform) {
    run(pythonExecutable, ['-m', 'pip', 'install', '--upgrade', 'pip']);
    run(pythonExecutable, ['-m', 'pip', 'install', '-r', path.join(desktopRoot, '..', 'backend', 'requirements.txt')]);
  } else if (target === 'win32') {
    installCrossWindowsDependencies();
  } else {
    console.warn(
      `Cross-target runtime downloaded, but dependencies were not installed. ` +
      `Build the ${target} installer on ${target} or use the target-specific build script.`,
    );
  }

  console.log(`Python runtime ready: ${pythonExecutable}`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
