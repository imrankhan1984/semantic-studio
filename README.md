<h1>
  <img src="frontend/public/logo.svg" width="28" height="28" alt="" valign="middle">
  Semantic Studio
</h1>

[![CI](https://github.com/imrankhan1984/semantic-studio/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/imrankhan1984/semantic-studio/actions/workflows/ci.yml)

**See, query and build ontologies and vocabularies (RDF, OWL, SKOS, SHACL) in your
browser.** It runs on your own computer, and your files stay there.

- **Explore** an ontology as an interactive graph, with each term explained in
  plain words.
- **Ask questions** by clicking, or write SPARQL yourself.
- **Build your own** by drawing on a canvas, filling in forms or writing Turtle.
- **Check it** with SHACL rules, a reasoner and built-in design checks.
- **Publish** it as a documentation website.
- **Let your AI agent help:** connect Claude or another agent, and it can read and
  review the projects you open to it, and propose changes for you to accept.

![The home page: New project, Open a file and Load from a URL, above four ready-made ontologies](docs/images/home.png)

## Install on Windows

You need no administrator rights, and nothing is installed.

1. Download `SemanticStudio-<version>-windows-x64.zip` from the
   [latest release](https://github.com/imrankhan1984/semantic-studio/releases/latest).
2. Right-click the zip, choose **Properties**, tick **Unblock** and click **OK**.
   (The release is not signed, so Windows would warn you otherwise.)
3. Unzip it anywhere and open **Start Semantic Studio**.

Your browser opens the app. To stop it, close the window that opened with it.

**To update,** unzip the new release and start it. Your work is kept in
`%LOCALAPPDATA%\semantic-studio`, not in the unzipped folder, so it is still there.

## Install on Mac or Linux

With [Docker](https://docs.docker.com/get-docker/):

```bash
git clone https://github.com/imrankhan1984/semantic-studio.git
cd semantic-studio
docker compose up --build
```

Then open <http://localhost:8000>. Only your own computer can reach it. There is
no sign-in, so [read this](docs/settings-and-data.md#who-can-reach-the-app) before
sharing it on a network.

## First steps

1. On the home screen, choose **Start the tour** for a short walk through an example.
2. Open **Space Exploration** and click a dot to read about it.
3. On **Query**, run one of the ready-made questions.
4. Choose **New project** to build your own, or **Open a file** to load one
   (Turtle, RDF/XML, OWL, JSON-LD, N-Triples, TriG and more).

## User guide

The [user guide](docs/user-guide.md) explains each page and feature:

- [Home](docs/user-guide.md#home)
- [Loading ontologies](docs/user-guide.md#loading-ontologies)
- [Exploring the graph](docs/user-guide.md#exploring-the-graph)
- [Building queries visually](docs/user-guide.md#building-queries-visually)
- [Projects](docs/user-guide.md#projects)
- [Checking and releasing a model](docs/user-guide.md#checking-and-releasing-a-model)
- [Working with an AI agent](docs/user-guide.md#working-with-an-ai-agent)
- [Publishing documentation](docs/user-guide.md#publishing-documentation)

## Learn more

| To | Read |
| --- | --- |
| Connect Claude or another AI agent, with a five-minute tutorial | [AI agents](docs/agents.md) |
| Set limits, a company proxy or certificates, or find your files | [Settings, network and data](docs/settings-and-data.md) |
| Run it from source, or change the code | [Development](docs/development.md) |

Found a problem or have an idea? [Open an issue](https://github.com/imrankhan1984/semantic-studio/issues).

Created by Imran Khan. Licensed under the Apache License 2.0: you may use, change
and share it, as long as you keep the credit in [NOTICE](NOTICE) and include the
[LICENSE](LICENSE).
