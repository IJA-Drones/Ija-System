# Changelog

## [1.2.0](https://github.com/IJA-Drones/Ija-System/compare/v1.1.0...v1.2.0) (2026-12-10)


### Features

* **denuncias:** enable sidebar display for Denúncias based on configuration ([1c7a4c4](https://github.com/IJA-Drones/Ija-System/commit/1c7a4c48d48beaafa20fcca4b4200f76c817bb8f))
* lava sacn + open AI ([e26a1ab](https://github.com/IJA-Drones/Ija-System/commit/e26a1ab61283dab7cf0e91710f0259989be70d26))
* **manutencao:** inclui controles remotos nas ordens de serviço ([4420782](https://github.com/IJA-Drones/Ija-System/commit/442078269ae8154ce872e57110cf4b8e866f43e1))
* **suporte:** mostra contadores na barra lateral ([2be51ee](https://github.com/IJA-Drones/Ija-System/commit/2be51ee4bea2bc73f37545eb2cb38b7a35a3000e))
* **suporte:** publica PDFs de conclusão nos chamados ([dbcbfdd](https://github.com/IJA-Drones/Ija-System/commit/dbcbfddd4434f5018cf8ba0b67e8113b3c5b5e00))
* **video:** retoma envios com o original no Painel Dev ([3bca58c](https://github.com/IJA-Drones/Ija-System/commit/3bca58c40f972e7c00be9073c281c784e17e3885))


### Bug Fixes

* **financeiro:** evita cortar o menu de fornecedores ([8a5d27c](https://github.com/IJA-Drones/Ija-System/commit/8a5d27c26a2ee2844a83673a9606cdc98a6af081))
* **financeiro:** permite o mesmo fornecedor em empresas diferentes ([78598bc](https://github.com/IJA-Drones/Ija-System/commit/78598bc276b9b3e43702b97f75ac4adcc92251a4))
* **financeiro:** preserva a empresa nas ações de fornecedores ([c238de3](https://github.com/IJA-Drones/Ija-System/commit/c238de3a2d7c1bf2e1022199669723c52dad104d))
* **financeiro:** separa cadastros de clientes por empresa ([8878d76](https://github.com/IJA-Drones/Ija-System/commit/8878d76f6dfd187fd0afbf3ec5da8ec5f5c97171))
* **financeiro:** usa fornecedor sem referência ao Agro ([7748a8b](https://github.com/IJA-Drones/Ija-System/commit/7748a8b665ad37d2655d3ffb73dd857d147f26a5))
* **financeiro:** valida documento duplicado de fornecedor ao salvar ([abeab00](https://github.com/IJA-Drones/Ija-System/commit/abeab0001c4c913e7beb03837692c78268e19695))
* **pdf:** include deslocamento total in contrato PDF output ([140e6fa](https://github.com/IJA-Drones/Ija-System/commit/140e6fa66aea8b418f2c1a0940b9db27ac777a4b))
* **suporte:** inclui o dia atual na estimativa de prazo ([1f9ef4b](https://github.com/IJA-Drones/Ija-System/commit/1f9ef4b51cbabfed0d2cbc5d81139784b319798b))
* **video:** distribui vagas de upload por conta ([1cbd052](https://github.com/IJA-Drones/Ija-System/commit/1cbd052eed3e61340ae37bfa158eba9872104c07))
* **video:** retoma o envio quando uma parte trava ([ad33648](https://github.com/IJA-Drones/Ija-System/commit/ad336484b0d914801184ed8e6e69d269cf87cd11))
* **video:** retoma uploads após reinício do serviço ([7c2c657](https://github.com/IJA-Drones/Ija-System/commit/7c2c65799786a71dafa4fc44bfc5627048589d5e))

## [1.1.0](https://github.com/IJA-Drones/Ija-System/compare/v1.0.0...v1.1.0) (2026-12-09)


### Features

* add release-please configuration and custom run script ([65c793b](https://github.com/IJA-Drones/Ija-System/commit/65c793b994e87df6f32e662713972c03486739fe))
* add release-please configuration and custom run script ([d68641d](https://github.com/IJA-Drones/Ija-System/commit/d68641d1927f673af0e911cf0243365a374efb8b))


### Bug Fixes

* update graphqlUrl to remove trailing '/graphql' from the environ… ([97d984b](https://github.com/IJA-Drones/Ija-System/commit/97d984b195aac29183e94491a33cb1344f9e3246))
* update graphqlUrl to remove trailing '/graphql' from the environment variable ([d47ce8a](https://github.com/IJA-Drones/Ija-System/commit/d47ce8a6ce173d2967f689aef72dce85692219aa))

## 1.0.0 (2026-12-09)


### Features

* add address blocking functionality with role-based permissions and audit logging ([f86a2b9](https://github.com/IJA-Drones/Ija-System/commit/f86a2b92166d6f2b88d1578507c04ce637763417))
* add versioning and release management with Release Please integ… ([7f8f3fd](https://github.com/IJA-Drones/Ija-System/commit/7f8f3fd34538ca33e2e9eb6ae67cbb232e62edd8))
* add versioning and release management with Release Please integration ([ca03001](https://github.com/IJA-Drones/Ija-System/commit/ca03001561e0993350b346b884306c7627f0a2ec))
* add video upload session management routes and technical smoke … ([aad2efc](https://github.com/IJA-Drones/Ija-System/commit/aad2efc86b88e6a9fce34cd04baab7400becd645))
* add video upload session management routes and technical smoke tests ([f79a1ec](https://github.com/IJA-Drones/Ija-System/commit/f79a1eceb666d46eb42d3af646992413f84b1acc))
* **analise-azul:** implement analysis feature for internal support t… ([e3b0782](https://github.com/IJA-Drones/Ija-System/commit/e3b078287677cf538e80822c91482c2b400e8d7d))
* **analise-azul:** implement analysis feature for internal support tickets with UI and backend integration ([5080976](https://github.com/IJA-Drones/Ija-System/commit/50809766d8aeafc820f0f8fd8d6735461580a0d7))
* **backup:** enhance database backup process with detailed error handling and configuration validation ([90e1666](https://github.com/IJA-Drones/Ija-System/commit/90e166662554eb1c91c522d952817dcc5533ef7b))
* **dev-video-uploads:** add video upload monitoring for developers ([706bb8a](https://github.com/IJA-Drones/Ija-System/commit/706bb8af233875987e67c44580744030d08a6641))
* **dev-video-uploads:** add video upload monitoring for developers ([a514a7e](https://github.com/IJA-Drones/Ija-System/commit/a514a7ec47b61dc752a5ac5befc3022ba2deb4f4))
* enhance error handling and routing evidence for improved diagnostics and user experience ([6c5f982](https://github.com/IJA-Drones/Ija-System/commit/6c5f982502306065997da7a6021fefa8cdaaace1))
* implement address status management for OS with role-based access and audit logging ([a18a41f](https://github.com/IJA-Drones/Ija-System/commit/a18a41fe4a8459bb0acbc7966a4e6b529548cb0b))
* Implement encrypted backups with AES-256 and support for Dropbox and Skybox ([22252ec](https://github.com/IJA-Drones/Ija-System/commit/22252ecb8f893641b25f13435b4ec842f5d152d7))
* Implement internal support ticketing system ([fda1b0a](https://github.com/IJA-Drones/Ija-System/commit/fda1b0a3b40aafe6d82c47594490523caf9b3f66))
* Implement internal support ticketing system ([49d6eb3](https://github.com/IJA-Drones/Ija-System/commit/49d6eb300f104f74b726378449c51171536e950e))
* implement persistent video upload queue with SQLite backend ([fcbdae0](https://github.com/IJA-Drones/Ija-System/commit/fcbdae06dcd003791147c255d894c818ef052127))
* implement persistent video upload queue with SQLite backend ([638dd0f](https://github.com/IJA-Drones/Ija-System/commit/638dd0fb631a0fe70e9cc97261664e91c8efde2f))
* **mobile:** enhance denuncia queries with user context and access control ([d66f075](https://github.com/IJA-Drones/Ija-System/commit/d66f075731a60558f136aabc620bbe47070c2e98))
* Remove legacy support and feedback references from various modules ([a2989cf](https://github.com/IJA-Drones/Ija-System/commit/a2989cfb4015be477bc4dc0b9400f30a215f538b))
* Remove legacy support and feedback references from various modules ([7c37793](https://github.com/IJA-Drones/Ija-System/commit/7c377932ae304bf907494d554ea05fdd5b4d6815))
* **video-upload-monitor:** enhance upload monitoring with start time and duration tracking ([4033c79](https://github.com/IJA-Drones/Ija-System/commit/4033c79a9ae2b3ae2b271d7a0473a81fec7e2b7d))
* **video-upload-monitor:** enhance upload monitoring with start time… ([d34398c](https://github.com/IJA-Drones/Ija-System/commit/d34398c90350ba5ea0400ee0d3868f041b07ffee))


### Bug Fixes

* **backup:** update BACKUP_PASSWORD validation and documentation for clarity ([916624e](https://github.com/IJA-Drones/Ija-System/commit/916624ea01d9831cc495fc1063d167306ce60888))
