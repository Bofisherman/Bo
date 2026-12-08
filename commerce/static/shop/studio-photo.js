/* One Save for product, photo and variants; avoid browser multipart File uploads. */
(() => {
  const form = document.getElementById("product_form") || document.getElementById("storycover_form");
  const story = form && form.id === "storycover_form";
  const photo = document.getElementById("id_photo");
  const feedback = document.getElementById("studio-save-feedback");
  if (!form || !photo || !feedback) return;

  let busy = false;
  function show(messages, error = false) {
    feedback.hidden = false;
    feedback.className = error ? "errornote" : "help";
    feedback.replaceChildren();
    for (const message of messages) {
      const line = document.createElement("p");
      line.textContent = message;
      feedback.append(line);
    }
    feedback.scrollIntoView({block: "nearest"});
  }

  // Non-destructive preview; the crop becomes a new upload only on Save.
  const editor = document.createElement("section");
  editor.className = "studio-photo-editor";
  editor.hidden = true;
  editor.innerHTML = `
    <h3>Product photo framing</h3>
    <p>Preview the square storefront image. Fit shows the entire product; Fill crops to the frame.</p>
    <div class="studio-crop-layout"><canvas width="400" height="400" aria-label="Product photo crop preview"></canvas>
      <div class="studio-crop-controls">
        <label>Framing <select data-crop="mode"><option value="fit">Fit entire photo</option><option value="fill">Fill square</option></select></label>
        <label>Zoom <input data-crop="zoom" type="range" min="1" max="3" step=".01" value="1"></label>
        <label>Horizontal position <input data-crop="x" type="range" min="-100" max="100" value="0"></label>
        <label>Vertical position <input data-crop="y" type="range" min="-100" max="100" value="0"></label>
        <button type="button" data-crop="reset">Reset framing</button>
        <button type="button" data-crop="original">Use original without crop</button>
      </div>
    </div><p class="help">Click Save once to apply the framing, product information and variants together.</p>`;
  photo.closest(".form-row").append(editor);
  const canvas = editor.querySelector("canvas");
  const controls = Object.fromEntries([...editor.querySelectorAll("[data-crop]")].map(el => [el.dataset.crop, el]));
  let source = null, loading = false, generation = 0, currentFile = null;
  let cropEnabled = false;
  function paint(target) {
    if (!source) return;
    const context = target.getContext("2d");
    const size = target.width;
    const ratio = (controls.mode.value === "fill" ? Math.max : Math.min)(size/source.naturalWidth, size/source.naturalHeight) * Number(controls.zoom.value);
    const w = source.naturalWidth * ratio, h = source.naturalHeight * ratio;
    const x = (size-w)/2 + Math.abs(size-w)/2 * Number(controls.x.value)/100;
    const y = (size-h)/2 + Math.abs(size-h)/2 * Number(controls.y.value)/100;
    context.fillStyle = "#f4f4f0";
    context.fillRect(0,0,size,size);
    context.drawImage(source,x,y,w,h);
  }
  function reset() {
    controls.mode.value = "fit"; controls.zoom.value = "1";
    controls.x.value = controls.y.value = "0"; paint(canvas);
  }
  async function loadPhoto(file) {
    const id = ++generation;
    loading = true; source = null; cropEnabled = false; currentFile = file;
    editor.hidden = true;
    if (!file) { loading = false; return; }
    if (file.size > 10 * 1024 * 1024) { loading = false; show(["Choose an image under 10 MB."], true); return; }
    const url = URL.createObjectURL(file);
    try {
      const image = new Image(); image.src = url; await image.decode();
      if (id !== generation) return;
      if (image.naturalWidth * image.naturalHeight > 40000000) throw new Error("Image dimensions are too large.");
      source = image; cropEnabled = !story; editor.hidden = story; if (!story) reset();
    } catch (error) {
      if (id === generation) show(["Unable to preview this image. Choose a valid JPG, PNG or WebP."], true);
    } finally { URL.revokeObjectURL(url); if (id === generation) loading = false; }
  }
  photo.addEventListener("change", () => loadPhoto(photo.files[0]));
  for (const control of [controls.mode, controls.zoom, controls.x, controls.y]) control.addEventListener("input", () => paint(canvas));
  controls.reset.addEventListener("click", reset);
  controls.original.addEventListener("click", () => {
    cropEnabled = false; editor.hidden = true;
    if (!photo.files[0]) currentFile = null;
  });
  const existing = document.querySelector(".field-thumbnail img.studio-thumbnail");
  if (existing) {
    const reframe = document.createElement("button");
    reframe.type = "button"; reframe.className = "studio-reframe";
    reframe.textContent = "Reframe current photo";
    photo.closest(".form-row").append(reframe);
    reframe.addEventListener("click", async () => {
      if (loading || busy) return;
      reframe.disabled = true;
      loading = true;
      const ticket = ++generation;
      try {
        const url = new URL(existing.src, location.href);
        if (url.origin !== location.origin) throw new Error("Invalid photo origin");
        const response = await fetch(url.href, {credentials:"same-origin"});
        if (!response.ok) throw new Error("Photo unavailable");
        const blob = await response.blob();
        if (ticket !== generation) return;
        photo.value = "";
        await loadPhoto(new File([blob], "reframed-photo.webp", {type:blob.type}));
      } catch (error) { if (ticket === generation) {loading = false; show(["Could not open the existing photo."], true);} }
      finally {reframe.disabled = false;}
    });
  }
  async function croppedPhoto() {
    if (!cropEnabled || !source) return currentFile;
    const output = document.createElement("canvas");
    output.width = output.height = 1200;
    paint(output);
    const blob = await new Promise(resolve => output.toBlob(resolve, "image/webp", .9));
    if (!blob) throw new Error("Photo processing failed");
    return new File([blob], blob.type === "image/webp" ? "product-framed.webp" : "product-framed.png", {type:blob.type});
  }

  form.addEventListener("submit", async (event) => {
    if (busy) { event.preventDefault(); return; }
    if (loading) { event.preventDefault(); show(["Wait for the photo preview to finish."], true); return; }
    const file = currentFile || (photo.files && photo.files[0]);
    if (!file) {
      form.enctype = "application/x-www-form-urlencoded";
      return;
    }
    // Related-object popup workflows retain Django's native submission.
    if (form.querySelector('input[name="_popup"]')) return;
    event.preventDefault();
    if (file.size > 10 * 1024 * 1024) {
      show(["Choose an image under 10 MB."], true); return;
    }
    const token = form.querySelector('input[name="csrfmiddlewaretoken"]');
    if (!token || !token.value) {
      show(["Reload this page before saving."], true); return;
    }
    const action = new URL(form.action || location.href, location.href);
    if (action.origin !== location.origin) {
      show(["Invalid save destination."], true); return;
    }
    const fields = [];
    for (const [name, value] of new FormData(form)) {
      if (typeof value === "string") fields.push([name, value]);
    }
    const submitter = event.submitter;
    fields.push(submitter && submitter.name
      ? [submitter.name, submitter.value] : ["_save", "Save"]);
    // Encode the preview after locking the form, before the single binary save.
    busy = true;
    let finalFile;
    try { finalFile = await croppedPhoto() || file; }
    catch (error) { busy = false; show(["Could not frame this photo. Try the original or choose another."], true); return; }
    const header = new TextEncoder().encode(JSON.stringify({fields, filename: finalFile.name}));
    if (header.length > 128 * 1024) {
      busy = false; show(["Product information is too large."], true); return;
    }
    busy = true;
    const buttons = Array.from(form.querySelectorAll('input[type="submit"],button[type="submit"]'))
      .filter((button) => !button.disabled);
    buttons.forEach((button) => button.disabled = true);
    show(["Saving product and photo…"]);
    try {
      const bytes = new Uint8Array(await finalFile.arrayBuffer());
      const body = new Uint8Array(4 + header.length + bytes.length);
      new DataView(body.buffer).setUint32(0, header.length);
      body.set(header, 4);
      body.set(bytes, 4 + header.length);
      const response = await fetch(action.href, {
        method: "POST", mode: "same-origin", credentials: "same-origin",
        headers: {"Content-Type": "application/octet-stream", "X-CSRFToken": token.value},
        body: body.buffer, redirect: "error"
      });
      if (response.status === 403) {
        show(["Security token expired or permission denied. Reload before saving again."], true);
        return;
      }
      const result = await response.json();
      if (!response.ok) {
        show(result.errors || [result.error || "Save failed."], true);
        return;
      }
      if (typeof result.redirect !== "string") throw new Error("Missing save destination.");
      const target = new URL(result.redirect, location.href);
      if (target.origin !== location.origin) throw new Error("Unexpected save destination.");
      location.assign(target.href);
    } catch (error) {
      show(["Unable to confirm the save. Check the product list before retrying."], true);
    } finally {
      busy = false;
      buttons.forEach((button) => button.disabled = false);
    }
  });
})();
