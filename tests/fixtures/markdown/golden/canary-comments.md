Public text before.

Inline %%CANARY_INLINE%% after.

%%CANARY_BLOCK%%
public line

%%
CANARY_BLOCK_MULTI
%%
public line

> %%CANARY_QUOTE%%
> public quote

- %%CANARY_LIST%%
- next item

# Heading %%CANARY_HEADING%%

| A | B |
| --- | --- |
| %%CANARY_CELL%% | 2 |

> [!note] Title %%CANARY_TITLE%%
> Body %%CANARY_BODY%%

[a %%CANARY_LINK%% b](x.md)

![a %%CANARY_ALT%% b](x.png)

==a %%CANARY_HIGHLIGHT%% b==

`%%literal_code%%`

```
%%literal_fence%%
```

<div>%%literal_raw%%</div>

[x](%%literal_dest%%)

[x](y "%%literal_title%%")

<https://x/%%literal_autolink%%>
