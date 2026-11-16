int calcula_media(int vetor_notas[], int n) {
  int soma_notas = 0;
  for (int i = 0; i <= n; i++) soma_notas += vetor_notas[i];
  return soma_notas / n;
}
