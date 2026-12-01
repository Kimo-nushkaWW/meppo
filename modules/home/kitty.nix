{ ... }:

{
  programs.kitty = {
    enable = true;
    extraConfig = "include colors.conf";

    font = {
      name = "Monocraft";
      size = 12;
    };

    settings = {
      background_opacity = "0.92";
      window_padding_width = 10;

      cursor_shape = "beam";
      cursor_blink_interval = "0.5";

      enable_audio_bell = false;
      confirm_os_window_close = 0;

      scrollback_lines = 10000;
      copy_on_select = "yes";

      tab_bar_edge = "top";
      tab_bar_style = "powerline";
      tab_powerline_style = "slanted";
    };

    keybindings = {
      "ctrl+shift+c" = "copy_to_clipboard";
      "ctrl+shift+v" = "paste_from_clipboard";
      "ctrl+shift+t" = "new_tab";
      "ctrl+shift+w" = "close_tab";
      "ctrl+plus" = "change_font_size all +1.0";
      "ctrl+minus" = "change_font_size all -1.0";
      "ctrl+0" = "change_font_size all 0";
    };
  };
}
