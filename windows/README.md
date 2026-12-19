# Windows terminal setup

Terminal Windows cho giống bên Mac: `z` (zoxide), prompt Oh My Posh, Nerd Font, Windows Terminal theme Catppuccin Mocha.

| Thành phần | Chi tiết |
|---|---|
| **zoxide** | `z <tên>` nhảy tới thư mục hay dùng, `zi` chọn bằng fzf |
| **Oh My Posh** | theme `ohmyposh/h-mocha.omp.json`: OS, user, path, git (nhánh, ahead/behind, thay đổi, stash), thời gian chạy lệnh (>0.5s), mã lỗi, node/python, giờ; transient prompt `❯`. Trong Terminal panel của app Claude (font không có icon) tự dùng `h-mocha-lite.omp.json`: cùng màu, chữ thay icon, tắt Terminal-Icons |
| **Nerd Font** | CaskaydiaCove NF (cài per-user qua `oh-my-posh font install`) |
| **Windows Terminal** | terminal mặc định, Catppuccin Mocha, acrylic 88%, padding 14/10, cursor bar, tab theme tối + Mica |
| **PSReadLine ≥ 2.2** | gợi ý lịch sử dạng ListView (F2 đổi Inline/List), ↑/↓ tìm theo prefix, Tab = menu, tô màu Mocha |
| **Terminal-Icons** | icon cho `ls` / `dir` |
| **fzf + PSFzf** | `Ctrl+T` tìm file, `Ctrl+R` tìm lịch sử |
| Tiện ích | `ll`, `..`, `...`, `which`, `touch`, `open` |

Dùng được cho cả Windows PowerShell 5.1 và PowerShell 7: `$PROFILE` của mỗi bản chỉ là 1 dòng dot-source `powershell/profile.ps1` trong repo này, nên sửa repo là áp dụng luôn.

## Cài

```powershell
git clone git@github.com:hoaiphongdev/dotfiles.git $HOME\dotfiles
powershell -ExecutionPolicy Bypass -File $HOME\dotfiles\windows\install.ps1
```

Chạy trong PowerShell thường (không cần admin), chạy lại nhiều lần không sao. Xong mở cửa sổ Windows Terminal mới.

Script sẽ:
1. Sao lưu `settings.json` của Windows Terminal, profile cũ và khoá `HKCU\Console\%%Startup` vào `~\terminal-setup-backup\<thời-gian>\`
2. `winget install` zoxide, Oh My Posh, fzf (per-user)
3. Cài font CaskaydiaCove NF
4. `Install-Module` PSReadLine mới, Terminal-Icons, PSFzf (CurrentUser)
5. `Set-ExecutionPolicy RemoteSigned -Scope CurrentUser` (mặc định Windows là Restricted: profile không chạy và PSReadLine mới hỏi "untrusted publisher" mỗi lần mở)
6. Ghi profile stub cho 5.1 và 7
7. Đặt Windows Terminal làm terminal mặc định
8. Merge theme/font/acrylic vào `settings.json` (giữ nguyên các profile sẵn có)

## Hoàn tác

```powershell
powershell -ExecutionPolicy Bypass -File $HOME\dotfiles\windows\uninstall.ps1             # khôi phục settings.json, profile, default terminal
powershell -ExecutionPolicy Bypass -File $HOME\dotfiles\windows\uninstall.ps1 -RemoveApps # + gỡ zoxide/OMP/fzf và các module
```

Mặc định lấy bản sao lưu cũ nhất (trạng thái trước lần cài đầu tiên); chọn bản khác bằng `-Backup <thư-mục>`.

Còn lại nếu muốn bỏ hẳn:
- Execution policy: `Set-ExecutionPolicy Undefined -Scope CurrentUser`
- Font: Settings → Personalization → Fonts → CaskaydiaCove NF → Uninstall
- Dữ liệu zoxide: `%LOCALAPPDATA%\zoxide\db.zo`

## Lưu ý

- Không chạy `install.ps1` từ bên trong app Claude desktop: app đó ảo hoá `HKCU`, nên execution policy / default terminal sẽ không áp dụng thật. Chạy trong Windows Terminal hoặc PowerShell thường.
- Bên Mac dùng Starship (`.config/starship.toml`); Windows dùng Oh My Posh vì có sẵn lệnh cài Nerd Font và chạy tốt trên PowerShell 5.1.
