(function () {
  function prefix() {
    var base = document.querySelector("base");
    if (!base) return "";
    try {
      var url = new URL(base.href, window.location.href);
      return url.pathname.replace(/\/$/, "");
    } catch (err) {
      return "";
    }
  }

  window.displayUrl = function (path) {
    var clean = String(path || "").replace(/^\//, "");
    var root = prefix();
    return (root ? root + "/" : "") + clean;
  };
})();
