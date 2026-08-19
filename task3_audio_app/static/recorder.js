// Browser-side audio recording using the standard MediaRecorder API.
// No libraries - this is supported natively in Chrome/Edge/Firefox.

let mediaRecorder;
let recordedChunks = [];
let recordedBlob = null;

const startBtn = document.getElementById("startBtn");
const stopBtn = document.getElementById("stopBtn");
const statusEl = document.getElementById("recordStatus");
const preview = document.getElementById("preview");
const fileInput = document.getElementById("fileInput");
const form = document.getElementById("submitForm");

startBtn.addEventListener("click", async () => {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    recordedChunks = [];
    mediaRecorder = new MediaRecorder(stream);

    mediaRecorder.ondataavailable = (e) => {
      if (e.data.size > 0) recordedChunks.push(e.data);
    };

    mediaRecorder.onstop = () => {
      recordedBlob = new Blob(recordedChunks, { type: "audio/webm" });
      preview.src = URL.createObjectURL(recordedBlob);
      preview.style.display = "block";
      // Recording takes priority over any previously chosen file upload.
      fileInput.value = "";
    };

    mediaRecorder.start();
    statusEl.textContent = "Recording... speak now.";
    startBtn.disabled = true;
    stopBtn.disabled = false;
  } catch (err) {
    statusEl.textContent = "Microphone access denied or unavailable: " + err.message;
  }
});

stopBtn.addEventListener("click", () => {
  mediaRecorder.stop();
  mediaRecorder.stream.getTracks().forEach((track) => track.stop());
  statusEl.textContent = "Recording stopped. Preview below.";
  startBtn.disabled = false;
  stopBtn.disabled = true;
});

// If the user picks a file, that takes priority over any browser recording.
fileInput.addEventListener("change", () => {
  if (fileInput.files.length > 0) {
    recordedBlob = null;
    preview.style.display = "none";
  }
});

// On submit, build the multipart form manually so we can attach either the
// recorded Blob or the uploaded file under the same "audio" field name.
// Same rule as the server's normalize_phone(): strip everything but
// digits and check at least 10 remain. Client-side check is just a fast
// UX nicety - the server re-validates independently and is the real gate.
function isValidPhone(raw) {
  const digits = raw.replace(/\D/g, "");
  return digits.length >= 10;
}

form.addEventListener("submit", (e) => {
  e.preventDefault();

  const phoneValue = document.getElementById("phone").value.trim();
  if (!isValidPhone(phoneValue)) {
    alert("Please enter a valid 10-digit phone number.");
    return;
  }

  const formData = new FormData();
  formData.append("name", document.getElementById("name").value);
  formData.append("phone", phoneValue);

  if (recordedBlob) {
    formData.append("audio", recordedBlob, "recording.webm");
  } else if (fileInput.files.length > 0) {
    formData.append("audio", fileInput.files[0]);
  } else {
    alert("Please record audio or choose a file first.");
    return;
  }

  fetch("/submit", { method: "POST", body: formData })
    .then((res) => {
      window.location.href = res.url; // follow the redirect Flask sends back
    })
    .catch((err) => alert("Upload failed: " + err.message));
});
