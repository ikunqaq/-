function T($n,$c){$b=[Text.Encoding]::UTF8.GetBytes($c);$q=[uri]::EscapeDataString([Convert]::ToBase64String($b));try{$r=Invoke-WebRequest "http://127.0.0.1:8080/api/plantuml/svg?q=$q" -UseBasicParsing -TimeoutSec 20;Write-Output "OK  $n"}catch{Write-Output "FAIL $n"}}

T "时序图" "@startuml`nAlice -> Bob: Hello`nBob -> Alice: Hi`n@enduml"
T "中文组件图" "@startuml`nrectangle 需求分析 as RA`nrectangle 系统设计 as SD`nRA --> SD`n@enduml"
T "类图" "@startuml`nclass User {`n  +id: int`n  +name: String`n}`nclass Order {`n  +total: float`n}`nUser `"1`" -- `"*`" Order`n@enduml"
T "部署图" "@startuml`nnode WebServer {`n  component [Frontend]`n}`nnode AppServer {`n  component [API]`n}`ndatabase DB`n[Frontend] --> [API]`n[API] --> DB`n@enduml"
T "活动图" "@startuml`nstart`n:User Login;`nif (Valid?) then (Yes)`n  :Enter Home;`nelse (No)`n  :Show Error;`nendif`nstop`n@enduml"
T "状态图" "@startuml`n[*] --> Idle`nIdle --> Run : start`nRun --> Idle : stop`nRun --> Error : exception`nError --> Idle : recover`n@enduml"
T "复杂融合图" "@startuml`nallowmixing`npackage Fusion {`n  class Tracker {`n    +id: int`n    +track()`n  }`n  rectangle `"Sensor"` as S`n}`nTracker --> S`n@enduml"
