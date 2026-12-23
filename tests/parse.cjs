const express = require("express");
const { ParseServer, FileSystemAdapter } = require("parse-server");

async function start() {
    const port = Number(process.env.EDUFLOW_PARSE_PORT);
    const server = new ParseServer({
        databaseURI: process.env.EDUFLOW_PARSE_DB,
        cloud: require.resolve("../back4app/cloud/main.js"),
        appId: "eduflow-test",
        masterKey: process.env.EDUFLOW_TEST_KEY,
        serverURL: "http://127.0.0.1:" + port,
        filesAdapter: new FileSystemAdapter("files"),
        allowClientClassCreation: false,
        silent: true,
    });
    await server.start();
    const app = express();
    app.use("/", server.app);
    app.listen(port, "127.0.0.1", () => console.log("ready"));
}

start().catch(error => {
    console.error(error.name);
    process.exit(1);
});
