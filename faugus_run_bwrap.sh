#!/usr/bin/bash -x

# we only set those if DRI_PRIME is set (use discrete gpu is checked)
# DRI_PRIME=1 is not enough for nvidia, it works but handoff is slow

__NV_PRIME_RENDER_OFFLOAD=""
__VK_LAYER_NV_optimus=""
__GLX_VENDOR_LIBRARY_NAME=""

if [ "${DRI_PRIME}" = "1" ]; then
    __NV_PRIME_RENDER_OFFLOAD=1
    __VK_LAYER_NV_optimus=NVIDIA_only
    __GLX_VENDOR_LIBRARY_NAME=nvidia
fi

bwrap_args=()

# parse pathsep-separated GAME_DIRS into a list of readonly binds
if [ -n "$GAME_DIRS" ]; then
	IFS=':' read -ra dirs <<< "$GAME_DIRS"
	for dir in "${dirs[@]}"; do
		dir=$(echo "$dir" | sed 's/^\s*//;s/\s*$//')
		if [ -n "$dir" ]; then
			bwrap_args+=(--bind "$dir" "$dir")
		fi
	done
fi

bwrap \
	--die-with-parent \
	--as-pid-1 \
	--unshare-user \
	--unshare-cgroup \
	--unshare-pid \
	--unshare-uts \
	--unshare-net \
	--new-session \
	--setenv DRI_PRIME "${DRI_PRIME}" \
	--setenv __NV_PRIME_RENDER_OFFLOAD "${__NV_PRIME_RENDER_OFFLOAD}" \
	--setenv __VK_LAYER_NV_optimus "${__VK_LAYER_NV_optimus}" \
	--setenv __GLX_VENDOR_LIBRARY_NAME "${__GLX_VENDOR_LIBRARY_NAME}" \
	--setenv GAMEID "${GAMEID}" \
	--setenv LOG_DIR "${LOG_DIR}" \
	--setenv PREVENT_SLEEP "${PREVENT_SLEEP}" \
	--setenv PROTONFIXES_DISABLE "${PROTONFIXES_DISABLE}" \
	--setenv WINEPREFIX "${WINEPREFIX}" \
	--ro-bind /usr /usr \
	--ro-bind /usr/lib /lib \
	--ro-bind /usr/lib64 /lib64 \
	--ro-bind /usr/bin /bin \
	--ro-bind /etc /etc \
	--ro-bind /sys /sys \
	"${bwrap_args[@]}" \
	--bind ${XDG_RUNTIME_DIR} ${XDG_RUNTIME_DIR} \
	--bind /tmp /tmp \
	--proc /proc \
	--dev-bind /dev /dev \
	--bind "${WINEPREFIX}" "${WINEPREFIX}" \
	--bind ~/.local/share/umu ~/.local/share/umu \
	--ro-bind ~/.config/faugus-launcher/games.json ~/.config/faugus-launcher/games.json \
	--ro-bind ~/.config/faugus-launcher/config.ini ~/.config/faugus-launcher/config.ini \
	--bind ~/.local/share/Steam ~/.local/share/Steam \
	--bind ~/.local/share/faugus-launcher ~/.local/share/faugus-launcher \
	--ro-bind ~/.Xauthority ~/.Xauthority \
	/bin/bash "$@"
