{ pkgs, ... }:
pkgs.rustPlatform.buildRustPackage rec {
  pname = "mcli";
  version = "1.7.0";

  src = pkgs.fetchFromGitHub {
    owner = "tarilka0gg";
    repo = "mcli";
    rev = "v${version}";
    hash = "sha256-9GDomlcEyjc1nkWXG0U3ljmVNcfTSSt5HdAxH06QWi8=";
  };

  cargoHash = "sha256-/rGfN7fh4lgW2h12okG4/t+6qIFZOlBBvJuAVxN+5qY=";

  nativeBuildInputs = [ pkgs.pkg-config ];
  buildInputs = [ pkgs.alsa-lib pkgs.sqlite pkgs.dbus ];

  postInstall = ''
    mv $out/bin/term-player $out/bin/music
  '';

  meta = {
    description = "Terminal music player for local library and SoundCloud";
    homepage = "https://github.com/tarilka0gg/mcli";
    mainProgram = "music";
  };
}