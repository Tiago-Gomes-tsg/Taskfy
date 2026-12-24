# Usar o Taskfy fora de casa

Na mesma rede, o celular e os computadores já se falam. Fora dela, o [Tailscale](https://tailscale.com) liga os seus aparelhos por um caminho particular, sem abrir portas no roteador. É de outra empresa, pede uma conta e tem um plano gratuito para uso pessoal. O Taskfy não instala nem configura o Tailscale por você.

## Antes

Em casa, conecte o celular ao computador em **Aparelhos** e confira se a sincronização funciona.

## Ligar

1. No computador, instale o Tailscale pelo [site oficial](https://tailscale.com/download) e entre com uma conta sua.
2. No celular, instale o Tailscale pela Google Play, entre com a **mesma conta** e aceite o pedido para criar uma VPN.
3. Feche e abra o Taskfy no computador. Em **Aparelhos**, o quadro **Usar fora de casa** mostra um endereço que começa com `100.`.
4. Ainda em casa, abra **Aparelhos** no celular e toque em **Sincronizar agora**. O celular aprende esse endereço sozinho.
5. Para testar, desligue o Wi-Fi do celular, deixe o Tailscale ligado e sincronize de novo.

Repita os passos 1 e 3 em cada computador.

## Se não conectar

- O computador precisa estar ligado, sem suspender, com o Taskfy aberto ou em segundo plano.
- O Tailscale precisa estar conectado nos dois. O Android só aceita uma VPN por vez, então outra VPN desliga o Tailscale.
- Se o Windows perguntar sobre o firewall, permita o Taskfy em redes privadas. Um antivírus com firewall próprio pode precisar da mesma permissão, para a porta TCP 47810.
- O Tailscale pede para entrar de novo a cada 180 dias. Em um computador que fica em casa, dá para desligar isso na página Machines da sua conta, em **Disable key expiry**. É mais cômodo e menos seguro.

## Segurança

O que passa entre os aparelhos vai cifrado pelo Taskfy, além da proteção do Tailscale. Estar na sua conta do Tailscale não basta para entrar: o aparelho precisa ter entrado no seu grupo, com um código ou com o seu clique em Permitir. O controle do computador também precisa estar liberado em **Aparelhos**.
