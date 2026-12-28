{
  description = "nota — YouTube Music player";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.11";

  outputs = { self, nixpkgs }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      each = f: nixpkgs.lib.genAttrs systems (s: f nixpkgs.legacyPackages.${s});
    in
    {
      packages = each (pkgs: rec {
        nota-ytm = pkgs.callPackage ./nota-ytm/nix/package.nix { };
        default = nota-ytm;
      });

      overlays.default = final: _prev: { nota-ytm = final.callPackage ./nota-ytm/nix/package.nix { }; };

      # programs.nota-ytm.enable = true;
      homeModules.default = import ./nota-ytm/nix/module.nix { inherit self; where = "home"; };
      nixosModules.default = import ./nota-ytm/nix/module.nix { inherit self; where = "system"; };
    };
}
