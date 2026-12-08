/* Keep ordinary admin submissions intact; offer a non-multipart photo upload. */
(() => {
  const form = document.getElementById("product_form");
  const photo = document.getElementById("id_photo");
  if (!form || !photo) return;

  form.addEventListener("submit", () => {
    // No selected file needs no multipart encoding.
    const hasFile = Array.from(form.querySelectorAll('input[type="file"]'))
      .some((input) => input.files && input.files.length > 0);
    form.enctype = hasFile ? "multipart/form-data" : "application/x-www-form-urlencoded";
  });

  const button = document.getElementById("studio-upload-photo");
  const status = document.getElementById("studio-photo-status");
  if (!button || !status) return;
  button.addEventListener("click", async () => {
    const file = photo.files && photo.files[0];
    const token = form.querySelector('input[name="csrfmiddlewaretoken"]');
    if (!file) { status.textContent = "Choose a photo first."; return; }
    if (file.size > 10 * 1024 * 1024) { status.textContent = "Choose an image under 10 MB."; return; }
    if (!token || !token.value) { status.textContent = "Reload the page, then try again."; return; }
    button.disabled = true;
    status.textContent = "Uploading…";
    try {
      // Materialize the bytes instead of transmitting the browser's File object
      // in a multipart payload, which avoids that upload pathway.
      const bytes = await file.arrayBuffer();
      const response = await fetch(button.dataset.url, {
        method: "POST",
        mode: "same-origin",
        credentials: "same-origin",
        headers: {"Content-Type": "application/octet-stream", "X-CSRFToken": token.value},
        body: bytes,
        redirect: "error"
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Upload failed.");
      photo.value = "";
      status.textContent = result.message;
    } catch (error) {
      status.textContent = "Photo upload failed. " + (error.message || "Please retry.");
    } finally {
      button.disabled = false;
    }
  });
})();
