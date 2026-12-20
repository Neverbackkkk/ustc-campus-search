param(
    [Parameter(Mandatory=$true)][ValidateSet('prepare','master','thrift')][string]$Action,
    [string]$State,
    [string]$Maven='mvn.cmd'
)
$ErrorActionPreference='Stop'
if (!$env:JAVA_HOME) { throw 'Set JAVA_HOME to a compatible JDK 21 installation.' }
$project=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (!$State) { $State=Join-Path $project '.runtime/hbase' }
$State=[IO.Path]::GetFullPath($State)
$jars=Join-Path $State 'jars'
$classes=Join-Path $State 'classes'
$conf=Join-Path $State 'conf'
$jdk=Join-Path $env:JAVA_HOME 'bin'
if ($Action -eq 'prepare') {
    New-Item -ItemType Directory -Force $jars,$classes | Out-Null
    & $Maven -B -q -f (Join-Path $project 'config/hbase-runtime.pom.xml') dependency:copy-dependencies '-DincludeScope=runtime' "-DoutputDirectory=$jars"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & python (Join-Path $PSScriptRoot 'local_config.py') $State
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & (Join-Path $jdk 'javac.exe') -cp "$jars/*" -d $classes (Join-Path $PSScriptRoot 'WindowsLocalFileSystem.java')
    exit $LASTEXITCODE
}
if (!(Test-Path $classes) -or !(Test-Path $conf)) { throw 'Run prepare first.' }
$classpath="$conf;$classes;$jars/*"
$opts=@('--add-opens=java.base/java.nio=ALL-UNNAMED','--add-opens=java.base/java.lang=ALL-UNNAMED','-Xmx1024m','-cp',$classpath)
if ($Action -eq 'master') {
    & (Join-Path $jdk 'java.exe') @opts org.apache.hadoop.hbase.master.HMaster start
} else {
    $port=if ($env:HBASE_PORT) { $env:HBASE_PORT } else { '9090' }
    & (Join-Path $jdk 'java.exe') @opts org.apache.hadoop.hbase.thrift.ThriftServer -b 127.0.0.1 -p $port start
}
exit $LASTEXITCODE

