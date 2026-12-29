const fs = require("node:fs");
const notices = [
  "react",
  "react-dom",
  "scheduler",
  "lucide-react",
  "@fontsource-variable/vazirmatn",
].map(
  (pkg) =>
    pkg + "\n" + fs.readFileSync("node_modules/" + pkg + "/LICENSE", "utf8"),
);
fs.writeFileSync("../skills/agentc/studio/NOTICE.txt", notices.join("\n\n"));
