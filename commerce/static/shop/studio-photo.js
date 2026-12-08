/* One Save for product, photo and variants; avoid browser multipart File uploads. */
(() => {
  const form = document.getElementById("product_form");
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

  form.addEventListener("submit", async (event) => {
    if (busy) { event.preventDefault(); return; }
    const file = photo.files && photo.files[0];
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
    const header = new TextEncoder().encode(JSON.stringify({fields, filename: file.name}));
    if (header.length > 128 * 1024) {
      show(["Product information is too large."], true); return;
    }
    busy = true;
    const buttons = Array.from(form.querySelectorAll('input[type="submit"],button[type="submit"]'))
      .filter((button) => !button.disabled);
    buttons.forEach((button) => button.disabled = true);
    show(["Saving product and photo…"]);
    try {
      const bytes = new Uint8Array(await file.arrayBuffer());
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
