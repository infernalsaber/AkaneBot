

# Akane Bot


<div align="center"> 

<img src="https://files.catbox.moe/ule0bb.png" width="250" />

[![Python 3.10](https://img.shields.io/badge/python-3.10-blue.svg)](https://www.python.org/downloads/release/python-3100/)
 [![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)

An discord bot for animanga related search and feed functions

Written in Python 3.10 in the [`hikari`](https://github.com/hikari-py/hikari) microframework,
using [`hikari-lightbulb`](https://github.com/tandemdude/hikari-lightbulb) and [`hikari-miru`](https://github.com/HyperGH/hikari-miru) to extend functionality.

</div>

## Navigation

1. [Features](#features)  
1. [Add to your Server](#adding-the-bot)
1. [Running it Locally](#run-locally)  
1. [Credits](#credits)  


## Adding the bot

To add the public instance of the bot, click [here](https://discord.com/oauth2/authorize?client_id=1070568737549332560&permissions=275952028736&scope=bot+applications.commands).

## Features

* Search for animanga/vn/games
* Make cool comparitive charts 
* Find the source (sauce)
* Anime update feeds
* Add/remove emotes

More coming soon...


## Run Locally


### Prerequisites
Before you start, you'll need to have [Python](https://www.python.org/downloads/) and [create a Discord app](https://discord.com/developers/applications) with the proper permissions:
- `applications.commands`
- `bot` (with Send Messages enabled)


Configuring the app is covered in detail in the [getting started guide](https://discord.com/developers/docs/getting-started).

Note: Remember to enable the text messages intent as it's required for prefix commands

### Setup project

First clone the project:
```
$ git clone https://github.com/infernalsaber/AkaneBot.git
```

***Note**:
You can also run the `SETUP.py` file (instructions in file)*

Open the directory and run
```
$ mv env.template .env
```

Now put your Discord Bot Token and [SauceNAO Token](https://saucenao.com/user.php) in the `.env` file

To customise the echo/quote templates, copy `assets/templates/templates.example.json` to `assets/templates/templates.json` and edit it (the example is used if it's missing)

### Install dependencies

Do
```
$ pip install -r requirements.txt
```
To install the dependencies

If you plan to modify the source code, do the same for `requirements_dev.txt`

If you're an active python developer, might want to create a [virtual environment first](https://www.freecodecamp.org/news/how-to-setup-virtual-environments-in-python/)


### Run the app

You're all set up now.

Run the following to get the bot running
```
$ python -OO main.py
```


Btw: <br>
i. replacing the owner id with your own would be a good idea <br>
ii. the emotes will break on your instance, so do replace them with equivalent ones 
<!-- ## Credits

**NOTE**: This bot bears no affiliation to Akane, the character from the Oshi no Ko series -->
