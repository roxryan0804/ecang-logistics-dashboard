Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$form = New-Object System.Windows.Forms.Form
$form.Text = "部署到 Render"
$form.Size = New-Object System.Drawing.Size(520,420)
$form.StartPosition = "CenterScreen"
$form.Icon = $null
$form.TopMost = $true

$font = New-Object System.Drawing.Font("Microsoft YaHei", 10)

$y = 20

# Title
$lbl = New-Object System.Windows.Forms.Label
$lbl.Text = "深圳探匠备货看板 · 部署到 Render"
$lbl.Font = New-Object System.Drawing.Font("Microsoft YaHei", 12, [System.Drawing.FontStyle]::Bold)
$lbl.Size = New-Object System.Drawing.Size(480,28)
$lbl.Location = New-Object System.Drawing.Point(20,$y)
$form.Controls.Add($lbl)
$y += 35

# GitHub URL
$lbl1 = New-Object System.Windows.Forms.Label
$lbl1.Text = "GitHub 仓库地址（在 github.com 新建仓库后获得）："
$lbl1.Font = $font
$lbl1.Size = New-Object System.Drawing.Size(470,20)
$lbl1.Location = New-Object System.Drawing.Point(20,$y)
$form.Controls.Add($lbl1)
$y += 22

$txt1 = New-Object System.Windows.Forms.TextBox
$txt1.Size = New-Object System.Drawing.Size(460,24)
$txt1.Location = New-Object System.Drawing.Point(20,$y)
$txt1.Font = $font
$form.Controls.Add($txt1)
$y += 35

# YQN API Key
$lbl2 = New-Object System.Windows.Forms.Label
$lbl2.Text = "运去哪 API Key："
$lbl2.Font = $font
$lbl2.Size = New-Object System.Drawing.Size(460,20)
$lbl2.Location = New-Object System.Drawing.Point(20,$y)
$form.Controls.Add($lbl2)
$y += 22

$txt2 = New-Object System.Windows.Forms.TextBox; $txt2.Text = "7rpuflb4p90pdxstzmhrx1dc2zmchtpv"
$txt2.Size = New-Object System.Drawing.Size(460,24)
$txt2.Location = New-Object System.Drawing.Point(20,$y)
$txt2.Font = $font
$txt2.PasswordChar = "*"
$form.Controls.Add($txt2)
$y += 35

# DeepSeek API Key
$lbl3 = New-Object System.Windows.Forms.Label
$lbl3.Text = "DeepSeek API Key："
$lbl3.Font = $font
$lbl3.Size = New-Object System.Drawing.Size(460,20)
$lbl3.Location = New-Object System.Drawing.Point(20,$y)
$form.Controls.Add($lbl3)
$y += 22

$txt3 = New-Object System.Windows.Forms.TextBox; $txt3.Text = "sk-39b7df4c9a6b4ae490ffaefe3a4ba1d3"
$txt3.Size = New-Object System.Drawing.Size(460,24)
$txt3.Location = New-Object System.Drawing.Point(20,$y)
$txt3.Font = $font
$txt3.PasswordChar = "*"
$form.Controls.Add($txt3)
$y += 40

# Status
$status = New-Object System.Windows.Forms.Label
$status.Text = "填写完毕后点击「部署」"
$status.Font = $font
$status.Size = New-Object System.Drawing.Size(460,20)
$status.Location = New-Object System.Drawing.Point(20,$y)
$status.ForeColor = [System.Drawing.Color]::Gray
$form.Controls.Add($status)
$y += 30

# Buttons
$btnDeploy = New-Object System.Windows.Forms.Button
$btnDeploy.Text = "部署到 Render"
$btnDeploy.Size = New-Object System.Drawing.Size(140,32)
$btnDeploy.Location = New-Object System.Drawing.Point(340,$y)
$btnDeploy.Font = New-Object System.Drawing.Font("Microsoft YaHei", 10)
$btnDeploy.BackColor = [System.Drawing.Color]::FromArgb(26,77,110)
$btnDeploy.ForeColor = [System.Drawing.Color]::White
$btnDeploy.FlatStyle = [System.Windows.Forms.FlatStyle]::Flat

$btnCancel = New-Object System.Windows.Forms.Button
$btnCancel.Text = "取消"
$btnCancel.Size = New-Object System.Drawing.Size(80,32)
$btnCancel.Location = New-Object System.Drawing.Point(250,$y)
$btnCancel.Font = $font
$form.Controls.Add($btnDeploy)
$form.Controls.Add($btnCancel)

$btnDeploy.Add_Click({
    $btnDeploy.Enabled = $false
    $status.Text = "正在部署..."
    $status.ForeColor = [System.Drawing.Color]::Blue
    $form.Refresh()
    
    $repoUrl = $txt1.Text.Trim()
    $yqnKey = $txt2.Text.Trim()
    $dsKey = $txt3.Text.Trim()
    
    if (-not $repoUrl) { $status.Text = "请输入 GitHub 仓库地址"; $status.ForeColor = "Red"; $btnDeploy.Enabled = $true; return }
    
    $script = {
        param($repoUrl, $yqnKey, $dsKey)
        $root = "C:\Users\r1309\Desktop\ecang-logistics-dashboard"
        Set-Location $root
        git init 2>&1 | Out-Null
        git add -A 2>&1 | Out-Null
        git commit -m "deploy" 2>&1 | Out-Null
        git remote add origin $repoUrl 2>&1 | Out-Null
        git push -u origin main 2>&1
    }
    
    $result = Start-Job -ScriptBlock $script -ArgumentList $repoUrl, $yqnKey, $dsKey
    Wait-Job $result -Timeout 120 | Out-Null
    $output = Receive-Job $result
    Remove-Job $result
    
    if ($output -match "error|fatal") {
        $status.Text = "部署失败：" + $output
        $status.ForeColor = "Red"
    } else {
        $status.Text = "代码已推送！去 https://render.com 点 Blueprint 部署"
        $status.ForeColor = "Green"
        $form.Refresh()
        [System.Windows.Forms.MessageBox]::Show("代码已推送到 GitHub！`n`n下一步：`n1. 打开 https://render.com`n2. 用 GitHub 登录`n3. Dashboard → New → Blueprint`n4. 选择你的仓库，填入 API Key`n5. 点 Apply，等 2 分钟", "部署完成", [System.Windows.Forms.MessageBoxButtons]::OK, [System.Windows.Forms.MessageBoxIcon]::Information)
    }
    $btnDeploy.Enabled = $true
})

$btnCancel.Add_Click({ $form.Close() })
$form.ShowDialog() | Out-Null

