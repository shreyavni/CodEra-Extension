chrome.storage.local.get(["geminiKey", "githubToken", "postToGithub"], (data) => {
  if (data.geminiKey) document.getElementById("geminiKey").value = data.geminiKey;
  if (data.githubToken) document.getElementById("githubToken").value = data.githubToken;
  document.getElementById("postToGithub").checked = Boolean(data.postToGithub);
});

document.getElementById("saveBtn").addEventListener("click", () => {
  const geminiKey = document.getElementById("geminiKey").value.trim();
  const githubToken = document.getElementById("githubToken").value.trim();
  const postToGithub = document.getElementById("postToGithub").checked;

  chrome.storage.local.set({ geminiKey, githubToken, postToGithub }, () => {
    document.getElementById("status").textContent = "Saved in browser storage!";
  });
});
