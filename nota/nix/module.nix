{ self, where }:
{ config, lib, pkgs, ... }:
let
  cfg = config.programs.nota-ytm;
in
{
  options.programs.nota-ytm = {
    enable = lib.mkEnableOption "nota-ytm, плеер YouTube Music";
    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
      defaultText = lib.literalExpression "nota-ytm из этого flake";
      description = "Какую сборку nota-ytm ставить.";
    };
  };

  options.programs.nota-ytm.autoUpdate = lib.mkOption {
    type = lib.types.bool;
    default = true;
    description = "Нота сама скачивает свои новые версии (подписанные) в ~/.local/share/nota-ytm/app.";
  };

  config = lib.mkIf cfg.enable (
    if where == "home"
    then { home.packages = [ (cfg.package.override { inherit (cfg) autoUpdate; }) ]; }
    else { environment.systemPackages = [ (cfg.package.override { inherit (cfg) autoUpdate; }) ]; }
  );
}
