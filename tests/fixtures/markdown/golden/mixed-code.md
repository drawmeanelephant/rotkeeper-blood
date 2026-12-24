# Mixed inline and fenced code

Inline `%%keep%%` and `==keep==` stay literal, while %%drop%% and ==mark== do not.

```md
%%fence%%
==fence==
> [!note] not a callout
```

~~~md
%%tilde%%
==tilde==
> [!note] not a callout
~~~

~~~~
```
%%nested%%
```
~~~~

    %%indented%%
    ==indented==

After fences: %%drop2%% and ==mark2==.
