"use strict";
document.getElementById("logout").addEventListener("click", async event => {
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const response = await fetch("/logout", {method: "POST", headers: {"X-Kenari-Action": "logout"}});
    if (!response.ok && response.status !== 401) throw new Error();
    location.replace("/login");
  } catch {
    document.getElementById("account-status").textContent = "Logout failed. Try again.";
    button.disabled = false;
  }
});
