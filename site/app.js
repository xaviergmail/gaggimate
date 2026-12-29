const $ = selector => document.querySelector(selector);
const form = $('form');
const installer = $('esp-web-install-button');
const [update] = form.elements.mode;
let builds;
let wanted = 'update'; // the visitor's own choice, kept while they look at a build that can't be updated to

const date = text => new Date(text).toLocaleDateString(undefined, { dateStyle: 'medium' });

function link(text, href) {
  const a = document.createElement('a');
  a.append(text);
  a.href = href;
  return a;
}

function details(build) {
  if (build.failed) return ["The newest version of this branch didn't build. ", link('See why', build.failed)];
  const parts = [`${build.version} · ${date(build.date)} · `];
  if (!build.preview) return [...parts, link("What's in it", build.url)];
  parts.push(link(`${build.commits} ${build.commits === 1 ? 'change' : 'changes'}`, build.url), ' on top of the official code');
  if (build.pull) parts.push(' · ', link(`#${build.pull.number} ${build.pull.title}`, build.pull.url));
  return parts;
}

function show(build) {
  const option = $('#build').content.cloneNode(true);
  const input = option.querySelector('input');
  input.value = build.id;
  input.disabled = Boolean(build.failed);
  option.querySelector('strong').append(build.name);
  option.querySelector('span').append(...details(build));
  $(build.preview ? '#previews' : '#official').append(option);
  if (build.preview) $('#previews').hidden = false;
}

function choose(event) {
  const { build, device, mode } = form.elements;
  if (event?.target.name === 'mode') wanted = event.target.value;
  const manifests = builds.find(({ id }) => id === build.value).targets[device.value];
  update.disabled = !manifests.update;
  mode.value = update.disabled ? 'install' : wanted;
  $('#can-update').hidden = update.disabled;
  $('#cannot-update').hidden = !update.disabled;
  $('#erase-hint').hidden = mode.value !== 'update';
  installer.manifest = manifests[mode.value];
}

// A display or headless board that runs GaggiMate says so over USB, so an update needn't ask about erasing it.
// If it already runs this version, the installer has to ask after all: its only other offer would be to erase the device.
installer.overrides = {
  checkSameFirmware: (manifest, info) =>
    form.elements.mode.value === 'update' && info.firmware === 'GaggiMate' && info.version !== manifest.version,
};

try {
  const reply = await fetch('builds.json', { cache: 'no-cache' });
  if (!reply.ok) throw new Error(`builds.json: HTTP ${reply.status}`);
  const site = await reply.json();
  builds = site.builds;
  builds.forEach(show);
  form.elements.build[0].checked = true;
  choose();
  form.addEventListener('change', choose);
  $('#refreshed').append(`Last updated ${new Date(site.refreshed).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}.`);
  $('#status').hidden = true;
  form.hidden = false;
} catch (error) {
  console.error(error);
  $('#status').textContent = "The builds didn't load. Reload the page to try again.";
}
