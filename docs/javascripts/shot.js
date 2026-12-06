/* Home page: opens the captures in a dialog. Without JavaScript, or with a
   modified click, the link opens the image itself. */
document.querySelectorAll(".home-window").forEach((link) => {
  link.addEventListener("click", (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
    event.preventDefault()
    const dialog = document.createElement("dialog")
    const thumbnail = link.querySelector("img")
    dialog.className = "shot"
    dialog.classList.toggle("shot--tall", +thumbnail.getAttribute("height") > +thumbnail.getAttribute("width"))
    dialog.setAttribute("aria-label", link.textContent.trim())
    const close = document.createElement("button")
    close.type = "button"
    close.textContent = "Close"
    const view = document.createElement("div")
    const image = new Image()
    image.src = link.href
    image.alt = thumbnail.alt
    view.append(image)
    dialog.append(close, view)
    // A click anywhere closes it. Escape does too, natively.
    dialog.addEventListener("click", () => dialog.close())
    dialog.addEventListener("close", () => dialog.remove())
    document.body.append(dialog)
    dialog.showModal()
  })
})
