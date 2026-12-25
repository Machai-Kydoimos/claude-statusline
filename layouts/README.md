# Layouts

The layouts that come with `statusline.sh`, as files. To use one, name it: `"layout": "split"`
in the config file, or `/sl split`. No file is needed for that.

They are here to copy and change. This starts one of your own, `mine`, from `split`:

```sh
mkdir -p ~/.config/claude-statusline/layouts
~/.claude/statusline.sh --layout split > ~/.config/claude-statusline/layouts/mine.json
~/.claude/statusline.sh --set layout=mine
```

The README explains [what a layout file holds](../README.md#a-layout-of-your-own) and shows
[each of these](../README.md#layouts).
