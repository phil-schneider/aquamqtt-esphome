// Saves the settings of the device as a file and in the browser, and loads them again.
customElements.whenDefined("esp-app").then(async () => {
  const SETTINGS = [];  // replaced by the build: "domain/name"
  if (!SETTINGS.length) return;
  const FORMAT = "aquamqtt-settings", STORED = "settings";
  const app = document.querySelector("esp-app");
  await app.updateComplete;

  const url = (id, action = "") =>
    location.pathname.replace(/\/$/, "") + "/" + id.split("/").map(encodeURIComponent).join("/") + action;
  const same = (a, b) => String(a) === String(b);

  // One request after the other, the device can only answer a few at the same time
  async function read(ids = SETTINGS) {
    const values = {};
    for (const id of ids) {
      const response = await fetch(url(id));
      if (!response.ok) throw new Error(`${id}: ${response.status}`);
      values[id] = (await response.json()).value;
    }
    return {format: FORMAT, created: new Date().toISOString(), settings: values};
  }

  async function write(id, value) {
    const action = id.startsWith("switch/") ? (value === true ? "/turn_on" : "/turn_off")
      : (id.startsWith("select/") ? "/set?option=" : "/set?value=") + encodeURIComponent(value);
    const response = await fetch(url(id, action), {
      method: "POST", headers: {"Content-Type": "application/x-www-form-urlencoded"},
    });
    if (!response.ok) throw new Error(`${id}: ${response.status}`);
  }

  function stored() {
    try {
      return JSON.parse(localStorage.getItem(STORED));
    } catch (error) {
      return null;
    }
  }
  function store(backup) {
    try {
      localStorage.setItem(STORED, JSON.stringify(backup));
    } catch (error) {}
    show();
  }
  function download(backup) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(backup, null, 2) + "\n"], {type: "application/json"}));
    link.download = `aquamqtt-settings-${backup.created.slice(0, 16).replace("T", "-").replace(":", "")}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  }

  // The card uses the styles of the page
  const element = (tag, properties = {}, ...children) => {
    const result = Object.assign(document.createElement(tag), properties);
    result.append(...children);
    return result;
  };
  const style = element("style", {textContent: `
    #settings .line {display:flex; align-items:center; gap:1em; min-height:40px; padding:0 .5em 0 1em}
    #settings .line:nth-child(2n) {background:#5a5a5a1a}
    #settings .line > :first-child {flex:1}
    #settings p {margin:0; padding:.6em 1em; font-size:.85em}
    #settings [hidden] {display:none}
  `});
  const file = element("input", {type: "file", accept: ".json,application/json", hidden: true});
  const button = (textContent, onclick) => element("button", {textContent, onclick, className: "abutton"});
  const line = (text, control) => element("div", {className: "line"}, element("span", {textContent: text}), control);
  const save = button("Save", () => run("Reading the settings ...", async () => {
    const backup = await read();
    store(backup);
    download(backup);
    return "Saved.";
  }));
  const choose = button("Choose file ...", () => file.click());
  const browser = button("", () => run("Loading ...", () => load(stored())));
  const restart = button("Restart now", () => run("The device restarts ...", async () => {
    await fetch(url("button/Restart", "/press"), {method: "POST"});
    restart_line.hidden = true;
    return "The device restarts, the page is back in a few seconds.";
  }));
  const restart_line = line("The loaded settings are active after a restart", restart);
  const status = element("p", {role: "status", hidden: true});
  const card = element("div", {id: "settings"}, style,
    element("div", {className: "tab-header", textContent: "Save settings"}),
    element("div", {className: "tab-container"},
      line("Settings of this device as a file", save),
      line("Load from a file", choose),
      line("Backup in this browser", browser),
      restart_line, status, file,
      element("p", {textContent: "Before each update with this page the settings are saved, as a file and in this browser. " +
        "Not included: passwords, and the values of the heat pump itself such as mode and temperature."})));
  restart_line.hidden = true;

  function show() {
    const backup = stored();
    browser.disabled = !backup;
    browser.textContent = backup ? `Load ${new Date(backup.created).toLocaleString()}` : "none";
  }
  function say(text) {
    status.textContent = text;
    status.hidden = !text;
  }
  let busy = false;
  async function run(text, action) {
    if (busy) return;
    busy = true;
    say(text);
    try {
      say(await action());
    } catch (error) {
      say(`That did not work: ${error.message}`);
    }
    busy = false;
  }

  async function load(backup) {
    const values = backup?.settings;
    if (backup?.format !== FORMAT || typeof values !== "object" || values === null)
      throw new Error("this is not a file with settings of AquaMQTT");
    const known = SETTINGS.filter((id) => ["string", "number", "boolean"].includes(typeof values[id]));
    if (!known.length) throw new Error("the file contains no settings of this firmware");
    const before = (await read(known)).settings;
    const changes = known.filter((id) => !same(before[id], values[id]));
    if (!changes.length) return "The device already has these settings.";
    for (const id of changes) {
      try {
        await write(id, values[id]);
      } catch (error) {}  // noticed by the comparison below
    }
    // The device takes over a value in its next loop
    await new Promise((resolve) => setTimeout(resolve, 1000));
    const after = (await read(changes)).settings;
    const failed = changes.filter((id) => !same(after[id], values[id]));
    if (failed.length < changes.length) restart_line.hidden = false;
    const names = (ids) => ids.map((id) => id.split("/")[1]).join(", ");
    return failed.length ? `Not accepted: ${names(failed)}.` : `Loaded: ${names(changes)}.`;
  }

  file.onchange = () => run("Loading ...", async () => {
    const content = await file.files[0].text();
    file.value = "";
    let backup;
    try {
      backup = JSON.parse(content);
    } catch (error) {
      throw new Error("this is not a file with settings of AquaMQTT");
    }
    return load(backup);
  });

  // Before an update
  app.shadowRoot.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!form.action.endsWith("/update") || !form.querySelector("input[type=file]")?.files.length) return;
    event.preventDefault();
    if (busy) return;
    try {
      say("Saving the settings before the update ...");
      const backup = await read();
      store({...backup, update: true});
      download(backup);
      await new Promise((resolve) => setTimeout(resolve, 1000));
    } catch (error) {
      if (!confirm("The settings could not be saved. Update anyway?")) return say("");
    }
    say("The update is being uploaded, please wait ...");
    form.submit();
  });

  // Not at the end of the column, there the page removes it when it adds the update
  app.shadowRoot.querySelector("esp-entity-table").after(card);
  show();

  // After an update
  const backup = stored();
  if (backup?.update) {
    run("Comparing the settings with those before the update ...", async () => {
      const ids = SETTINGS.filter((id) => id in backup.settings);
      const values = (await read(ids)).settings;
      const missing = ids.filter((id) => !same(values[id], backup.settings[id]));
      store({...backup, update: undefined});
      if (!missing.length) return "All settings are the same as before the update.";
      return `Different from before the update: ${missing.map((id) => id.split("/")[1]).join(", ")}. ` +
        "\"Backup in this browser\" restores them.";
    });
  }
});
